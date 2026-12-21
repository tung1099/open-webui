"""Phone + OTP sign-in through the Viettel AI gateway, and the per-user token used on model calls.

The gateway owns accounts and OTPs. This module only relays: it never checks a code itself.

  access token   short JWT (~15 min). Sent as `Authorization: Bearer` on model calls. Stored encrypted in the
                 database so every worker sees the same one; never sent to the browser.
  refresh token  ~7 days. Same storage. Used to renew the access token before it lapses.

Errors from the gateway become `GatewayAuthError` with a stable `code` the UI can act on.
"""

import asyncio
import ipaddress
import logging
import re
import socket
import time
import unicodedata
from typing import Any
from urllib.parse import urlsplit

import aiohttp
import jwt
from aiohttp.abc import AbstractResolver
from open_webui.env import (
    AIOHTTP_CLIENT_SESSION_SSL,
    ENABLE_VIETTEL_LOGIN,
    VIETTEL_AI_BASE_IP,
    VIETTEL_AI_BASE_URL,
    VIETTEL_AUTH_REQUEST_TIMEOUT_SECONDS,
    VIETTEL_OTP_AUTH_PATH,
    VIETTEL_TRACE_TAGS,
    VIETTEL_TRACE_TAGS_VALUE,
    VIETTEL_TRACE_USER_PREFIX,
)
from open_webui.models.viettel_gateway_sessions import ViettelGatewaySessions
from open_webui.utils.json_codec import JSONCodec

log = logging.getLogger(__name__)

AUTH_METHOD = 'viettel_gateway'  # `auth_type` of a model connection, and the oauth `provider` key of the user

DEFAULT_ACCESS_TTL = 15 * 60  # when the JWT carries no exp/iat
DEFAULT_REFRESH_TTL = 7 * 24 * 3600
REFRESH_MARGIN = 60  # renew this long before the access token lapses
SEND_MARGIN = 10  # a call never leaves with a token that lapses sooner
REJECTED_COOLDOWN = 30  # a 401 from the model API forces at most one refresh per this many seconds

_PHONE_RE = re.compile(r'^0[35789]\d{8}$')
_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

# Statuses the UI is told about, by error code.
_HTTP_STATUS = {
    'not_registered': 404,
    'already_registered': 409,
    'invalid': 400,
    'wrong_code': 400,
    'rejected': 401,
    'rate_limited': 429,
    'server': 502,
    'network': 503,
    'not_signed_in': 401,
}

_DEFAULT_MESSAGE = {
    'not_registered': 'Số điện thoại chưa có tài khoản.',
    'already_registered': 'Số điện thoại này đã được đăng ký.',
    'invalid': 'Thông tin không hợp lệ.',
    'wrong_code': 'Mã OTP không đúng hoặc đã hết hạn.',
    'rejected': 'Phiên đăng nhập không còn hiệu lực. Vui lòng đăng nhập lại.',
    'rate_limited': 'Bạn thao tác quá nhanh. Vui lòng đợi vài phút rồi thử lại.',
    'server': 'Máy chủ đang gặp lỗi. Vui lòng thử lại sau.',
    'network': 'Không kết nối được tới máy chủ. Vui lòng kiểm tra mạng.',
    'not_signed_in': 'Bạn chưa đăng nhập.',
}


class GatewayAuthError(Exception):
    def __init__(self, code: str, message: str | None = None):
        self.code = code
        self.status_code = _HTTP_STATUS.get(code, 500)
        self.message = message or _DEFAULT_MESSAGE.get(code, 'Đã có lỗi xảy ra.')
        super().__init__(self.message)


####################################
# Gateway URLs
####################################


def gateway_origin() -> str:
    parts = urlsplit(VIETTEL_AI_BASE_URL)
    return f'{parts.scheme}://{parts.netloc}'


def auth_base_url() -> str:
    return f'{gateway_origin()}{VIETTEL_OTP_AUTH_PATH}'


def is_gateway_url(url: str | None) -> bool:
    """True when `url` points at the gateway: same host as VIETTEL_AI_BASE_URL."""
    if not url:
        return False
    return urlsplit(url).netloc.lower() == urlsplit(VIETTEL_AI_BASE_URL).netloc.lower()


####################################
# Phone and user data
####################################


def normalize_phone(raw: str | None) -> str:
    """0912 345 678, 912345678, +84912345678 and 84912345678 all become 0912345678."""
    phone = re.sub(r'[\s.\-()]', '', str(raw or ''))
    if phone.startswith('+84'):
        phone = '0' + phone[3:]
    elif phone.startswith('84') and len(phone) == 11:
        phone = '0' + phone[2:]
    elif re.fullmatch(r'[35789]\d{8}', phone):
        phone = '0' + phone  # typed after a +84 prefix, without the leading zero
    if not _PHONE_RE.match(phone):
        raise GatewayAuthError('invalid', 'Số điện thoại không hợp lệ.')
    return phone


def _clean_text(value, limit: int) -> str | None:
    value = str(value).strip() if value is not None else ''
    return value[:limit] if value else None


def normalize_gateway_user(raw: dict | None, phone: str) -> dict:
    """The gateway fills name, e-mail and username with `user_<phone>`-style defaults; those count as empty."""
    raw = raw if isinstance(raw, dict) else {}

    def real(value, *placeholder_prefixes):
        value = _clean_text(value, 200)
        if not value:
            return None
        lowered = value.lower()
        if any(lowered.startswith(p) for p in placeholder_prefixes) and phone in value:
            return None
        return value

    return {
        'id': str(raw.get('id') or raw.get('_id') or ''),
        'phone': normalize_phone(raw.get('mobile_phone') or phone),
        'name': real(raw.get('fullName') or raw.get('full_name') or raw.get('name'), 'user_'),
        'email': real(raw.get('email'), 'email_'),
        'username': real(raw.get('username'), 'user_'),
    }


def _validate_registration(fields: dict) -> dict:
    """Optional profile fields of a sign-up. A province and a department go together or not at all."""
    body = {}
    full_name = _clean_text(fields.get('full_name'), 100)
    email = _clean_text(fields.get('email'), 200)
    if full_name:
        body['fullName'] = full_name
    if email:
        if not _EMAIL_RE.match(email):
            raise GatewayAuthError('invalid', 'Email không hợp lệ.')
        body['email'] = email
    province_id = _clean_text(fields.get('province_id'), 64)
    department_id = _clean_text(fields.get('department_id'), 64)
    if province_id and department_id:
        body['provinceId'] = province_id
        body['departmentId'] = department_id
    return body


####################################
# HTTP client
####################################


class _PinnedResolver(AbstractResolver):
    """Resolve the gateway host to a fixed IP. Host header and TLS SNI still carry the hostname."""

    def __init__(self, host: str, ip: str):
        self._host = host
        self._ip = ip
        self._family = socket.AF_INET6 if ipaddress.ip_address(ip).version == 6 else socket.AF_INET

    async def resolve(self, host, port=0, family=socket.AF_INET):
        if host == self._host:
            return [{'hostname': host, 'host': self._ip, 'port': port, 'family': self._family, 'proto': 0, 'flags': 0}]
        return await aiohttp.DefaultResolver().resolve(host, port, family)

    async def close(self):
        pass


def _connector() -> aiohttp.TCPConnector | None:
    if not VIETTEL_AI_BASE_IP:
        return None
    try:
        return aiohttp.TCPConnector(
            resolver=_PinnedResolver(urlsplit(VIETTEL_AI_BASE_URL).hostname, VIETTEL_AI_BASE_IP)
        )
    except ValueError:
        log.warning('VIETTEL_AI_BASE_IP is not an IP address, ignoring it')
        return None


def _error_from_response(status: int, body, *, verifying: bool = False) -> GatewayAuthError:
    error_code = body.get('errorCode') if isinstance(body, dict) else None
    message = None
    if isinstance(body, dict):
        message = body.get('message') or body.get('error') or body.get('detail')
        if not isinstance(message, str):
            message = None

    if status == 404 and error_code == 'notRegistered':
        return GatewayAuthError('not_registered', message)
    if status == 409 and error_code == 'alreadyRegistered':
        return GatewayAuthError('already_registered', message)
    if status == 400:
        return GatewayAuthError('wrong_code' if verifying else 'invalid', message)
    if status in (401, 403):
        return GatewayAuthError('rejected', message)
    if status == 429:
        return GatewayAuthError('rate_limited', message)
    return GatewayAuthError('server', message if status < 500 else None)


async def _call(
    method: str,
    path: str,
    *,
    json: dict | None = None,
    params: dict | None = None,
    bearer: str | None = None,
    verifying: bool = False,
) -> tuple[dict | list, Any]:
    headers = {'Accept': 'application/json'}
    if json is not None:
        headers['Content-Type'] = 'application/json'
    if bearer:
        headers['Authorization'] = f'Bearer {bearer}'

    try:
        async with aiohttp.ClientSession(
            connector=_connector(),
            timeout=aiohttp.ClientTimeout(total=VIETTEL_AUTH_REQUEST_TIMEOUT_SECONDS),
            trust_env=True,
        ) as session:
            async with session.request(
                method,
                f'{auth_base_url()}{path}',
                json=json,
                params=params,
                headers=headers,
                ssl=AIOHTTP_CLIENT_SESSION_SSL,
            ) as response:
                try:
                    body = await response.json(loads=JSONCodec.loads, content_type=None)
                except Exception:
                    body = {}
                if response.status >= 400:
                    raise _error_from_response(response.status, body, verifying=verifying)
                return body, response.headers
    except GatewayAuthError:
        raise
    except (TimeoutError, aiohttp.ClientError, OSError) as e:
        log.warning('Gateway request %s %s failed: %s', method, path, e)
        raise GatewayAuthError('network')


def _refresh_token_from(body: dict, headers) -> str | None:
    """JSON `refreshToken`, else the `refreshToken` cookie the gateway set."""
    value = body.get('refreshToken') if isinstance(body, dict) else None
    if value:
        return str(value)
    try:
        cookies = headers.getall('Set-Cookie', [])
    except AttributeError:
        cookies = []
    for cookie in cookies:
        match = re.match(r'\s*refreshToken=([^;]+)', cookie)
        if match:
            return match.group(1)
    return None


def _claims(token: str) -> dict:
    try:
        return jwt.decode(token, options={'verify_signature': False, 'verify_exp': False}) or {}
    except Exception:
        return {}


def _access_expiry(token: str, now: int) -> int:
    """`exp` of the access token. When it has none, `iat` plus the usual lifetime, else 15 minutes from now."""
    claims = _claims(token)
    if isinstance(claims.get('exp'), (int, float)):
        return int(claims['exp'])
    if isinstance(claims.get('iat'), (int, float)):
        return int(claims['iat']) + DEFAULT_ACCESS_TTL
    return now + DEFAULT_ACCESS_TTL


def _refresh_expiry(token: str, now: int) -> int:
    exp = _claims(token).get('exp')
    return int(exp) if isinstance(exp, (int, float)) else now + DEFAULT_REFRESH_TTL


def _session_from(body, headers, phone: str) -> dict:
    if not isinstance(body, dict) or not body.get('token'):
        raise GatewayAuthError('server', 'Máy chủ trả về dữ liệu không hợp lệ.')
    refresh_token = _refresh_token_from(body, headers)
    if not refresh_token:
        raise GatewayAuthError('server', 'Máy chủ không cấp phiên đăng nhập.')
    return {
        'access_token': str(body['token']),
        'refresh_token': refresh_token,
        'user': normalize_gateway_user(body.get('user'), phone),
    }


####################################
# Gateway API
####################################


async def send_otp(phone: str) -> None:
    await _call('POST', '/phone/send-otp', json={'phone': normalize_phone(phone)})


async def verify_otp(phone: str, code: str) -> dict:
    phone = normalize_phone(phone)
    body, headers = await _call('POST', '/phone/verify-otp', json={'phone': phone, 'otp': _otp(code)}, verifying=True)
    return _session_from(body, headers, phone)


async def list_provinces() -> list:
    body, _ = await _call('GET', '/phone/register/provinces')
    return body if isinstance(body, list) else []


async def list_departments(province_id: str) -> list:
    body, _ = await _call('GET', '/phone/register/departments', params={'provinceId': province_id})
    return body if isinstance(body, list) else []


async def register_send_otp(phone: str, fields: dict) -> None:
    phone = normalize_phone(phone)
    await _call('POST', '/phone/register/send-otp', json={'phone': phone, **_validate_registration(fields)})


async def register_verify_otp(phone: str, code: str, fields: dict) -> dict:
    phone = normalize_phone(phone)
    body, headers = await _call(
        'POST',
        '/phone/register/verify-otp',
        json={'phone': phone, 'otp': _otp(code), **_validate_registration(fields)},
        verifying=True,
    )
    return _session_from(body, headers, phone)


async def _refresh(refresh_token: str) -> dict:
    body, headers = await _call('POST', '/refresh', json={'refreshToken': refresh_token})
    if not isinstance(body, dict) or not body.get('token'):
        raise GatewayAuthError('server')
    return {
        'access_token': str(body['token']),
        # The gateway may keep the old refresh token if it does not rotate it.
        'refresh_token': _refresh_token_from(body, headers) or refresh_token,
    }


async def _logout(access_token: str, refresh_token: str) -> None:
    await _call('POST', '/logout', json={'refreshToken': refresh_token}, bearer=access_token)


def _otp(code: str) -> str:
    code = re.sub(r'\D', '', str(code or ''))
    if len(code) != 6:
        raise GatewayAuthError('wrong_code', 'Mã OTP gồm 6 chữ số.')
    return code


####################################
# Per-user session
####################################

_locks: dict[str, asyncio.Lock] = {}
_last_rejected: dict[str, float] = {}


def _lock_for(user_id: str) -> asyncio.Lock:
    lock = _locks.get(user_id)
    if lock is None:
        lock = _locks[user_id] = asyncio.Lock()
    return lock


async def store_session(user_id: str, session: dict) -> None:
    now = int(time.time())
    await ViettelGatewaySessions.save(
        user_id,
        session['user']['phone'],
        session['access_token'],
        session['refresh_token'],
        _access_expiry(session['access_token'], now),
        _refresh_expiry(session['refresh_token'], now),
    )


async def _renew(user_id: str, stored: dict) -> dict | None:
    """Swap the refresh token for a new pair. None, and the session dropped, when the gateway rejects it."""
    try:
        renewed = await _refresh(stored['refresh_token'])
    except GatewayAuthError as e:
        if e.code == 'rejected':
            await ViettelGatewaySessions.delete(user_id)
            return None
        raise
    now = int(time.time())
    access_expires_at = _access_expiry(renewed['access_token'], now)
    await ViettelGatewaySessions.save(
        user_id,
        stored['phone'],
        renewed['access_token'],
        renewed['refresh_token'],
        access_expires_at,
        _refresh_expiry(renewed['refresh_token'], now),
    )
    return {**stored, **renewed, 'access_expires_at': access_expires_at}


async def get_access_token(user_id: str, *, force: bool = False) -> str | None:
    """A gateway access token for the user that stays valid for at least SEND_MARGIN seconds.

    Renews it first when needed. None when the user has no gateway session, or the gateway ended it.
    A refresh that fails on the network leaves a still-valid token in use, and raises when there is none.
    """
    stored = await ViettelGatewaySessions.get(user_id)
    if not stored:
        return None

    def usable(session: dict) -> bool:
        return session['access_expires_at'] - time.time() > (REFRESH_MARGIN if not force else 10**9)

    if usable(stored):
        return stored['access_token']

    async with _lock_for(user_id):
        # Another request may have renewed it while this one waited.
        stored = await ViettelGatewaySessions.get(user_id)
        if not stored:
            return None
        if usable(stored):
            return stored['access_token']
        try:
            renewed = await _renew(user_id, stored)
        except GatewayAuthError:
            if stored['access_expires_at'] - time.time() > SEND_MARGIN and not force:
                return stored['access_token']
            raise
        return renewed['access_token'] if renewed else None


async def token_rejected(user_id: str) -> str | None:
    """The model API answered 401. Get a new token, at most once per REJECTED_COOLDOWN seconds."""
    now = time.monotonic()
    if now - _last_rejected.get(user_id, -REJECTED_COOLDOWN) < REJECTED_COOLDOWN:
        return None
    _last_rejected[user_id] = now
    try:
        return await get_access_token(user_id, force=True)
    except GatewayAuthError:
        return None


async def end_session(user_id: str) -> None:
    """Drop the stored session at once, then tell the gateway in the background. Network errors only get logged."""
    stored = await ViettelGatewaySessions.get(user_id)
    await ViettelGatewaySessions.delete(user_id)
    _locks.pop(user_id, None)
    _last_rejected.pop(user_id, None)
    if not stored:
        return

    async def revoke():
        try:
            access_token = stored['access_token']
            if stored['access_expires_at'] - time.time() <= SEND_MARGIN:
                access_token = (await _refresh(stored['refresh_token']))['access_token']
            await _logout(access_token, stored['refresh_token'])
        except Exception as e:
            log.info('Gateway logout failed for user %s: %s', user_id, e)

    asyncio.create_task(revoke())


####################################
# Model call headers
####################################


def _ascii(value: str | None) -> str:
    """Without Vietnamese diacritics, so the value is safe in an HTTP header."""
    value = unicodedata.normalize('NFD', (value or '').replace('đ', 'd').replace('Đ', 'D'))
    value = ''.join(c for c in value if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^A-Za-z0-9@._+-]+', '-', value).strip('-')


def trace_headers(user) -> dict:
    """`X-User-Id: <prefix>_<phone>_<email>_<name>` and `X-Trace-Tags`, for Langfuse."""
    if not VIETTEL_TRACE_TAGS or not user:
        return {}
    phone = _ascii(((getattr(user, 'oauth', None) or {}).get(AUTH_METHOD) or {}).get('sub'))
    email = _ascii(user.email) if user.email and not user.email.endswith('.local') else ''
    parts = [VIETTEL_TRACE_USER_PREFIX, phone, email, _ascii(user.name)]
    headers = {'X-User-Id': '_'.join(p for p in parts if p)}
    if VIETTEL_TRACE_TAGS_VALUE:
        headers['X-Trace-Tags'] = VIETTEL_TRACE_TAGS_VALUE
    return headers


def gateway_enabled() -> bool:
    return ENABLE_VIETTEL_LOGIN


####################################
# Model connection
####################################


async def ensure_model_connection() -> None:
    """Make sure the gateway is one of the OpenAI-compatible connections, using each user's own token.

    A connection the admin already added for the same URL is kept; only an unset auth type is filled in.
    """
    from open_webui.models.config import Config

    values = await Config.get_many('openai.api_base_urls', 'openai.api_keys', 'openai.api_configs')
    urls = list(values.get('openai.api_base_urls') or [])
    keys = list(values.get('openai.api_keys') or [])
    configs = dict(values.get('openai.api_configs') or {})
    keys += [''] * (len(urls) - len(keys))

    wanted = VIETTEL_AI_BASE_URL.rstrip('/')
    index = next((i for i, url in enumerate(urls) if url.rstrip('/') == wanted), None)
    if index is None:
        urls.append(VIETTEL_AI_BASE_URL)
        keys.append('')
        index = len(urls) - 1
        configs[str(index)] = {'enable': True, 'auth_type': AUTH_METHOD}
    else:
        config = dict(configs.get(str(index), configs.get(urls[index], {})))
        if config.get('auth_type') in (None, 'bearer') and not keys[index]:
            config['auth_type'] = AUTH_METHOD
            configs[str(index)] = config
        elif config.get('auth_type') != AUTH_METHOD:
            return  # the admin set this connection up on purpose

    await Config.upsert(
        {
            'openai.enable': True,
            'openai.api_base_urls': urls,
            'openai.api_keys': keys,
            'openai.api_configs': configs,
        }
    )
    log.info('Viettel AI gateway connection ready: %s', VIETTEL_AI_BASE_URL)


####################################
# Upstream limits
####################################


def quota_error(status: int, body) -> tuple[int, Any]:
    """429 for a daily token limit or an exhausted budget becomes 402, so clients stop retrying."""
    text = JSONCodec.dumps(body) if not isinstance(body, str) else body
    if status == 429 and ('user_tpd_limit' in text or 'budget_exceeded' in text):
        return 402, {
            'error': {
                'message': 'Bạn đã dùng hết hạn mức sử dụng trong ngày. Vui lòng thử lại vào ngày mai.',
                'code': 402,
            }
        }
    return status, body
