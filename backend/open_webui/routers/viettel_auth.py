"""Sign in with a phone number and an OTP sent by the Viettel AI gateway.

  POST /phone/send-otp            number has an account -> OTP sent. 404 `not_registered`: the UI moves on to sign-up.
  POST /phone/verify-otp          OTP right -> session
  GET  /register/provinces        provinces for the sign-up form
  GET  /register/departments      departments of one province
  POST /register/send-otp         OTP for a new account, with the optional profile
  POST /register/verify-otp       OTP right -> account created, session

The gateway tokens stay on the server. The browser gets an ordinary Open WebUI session.
"""

import logging
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse, Response
from open_webui.env import (
    ENABLE_VIETTEL_LOGIN,
    VIETTEL_ADMIN_PHONES,
    VIETTEL_DEFAULT_ROLE,
    VIETTEL_OTP_RESEND_SECONDS,
    VIETTEL_OTP_TTL_MINUTES,
)
from open_webui.internal.db import get_async_session
from open_webui.models.users import Users
from open_webui.routers.auths import require_login_method, signup_handler
from open_webui.utils import viettel_gateway as gateway
from open_webui.utils.auth import create_signin_response
from open_webui.utils.rate_limit import RateLimiter
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger(__name__)


def require_enabled():
    if not ENABLE_VIETTEL_LOGIN:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail='Not found')


router = APIRouter(dependencies=[Depends(require_enabled)])

# The gateway rate-limits too. These keep one number or one address from using up its allowance.
send_otp_phone_limiter = RateLimiter(limit=5, window=10 * 60)
send_otp_ip_limiter = RateLimiter(limit=30, window=10 * 60)
verify_otp_phone_limiter = RateLimiter(limit=10, window=5 * 60)
register_options_limiter = RateLimiter(limit=60, window=60)


class PhoneForm(BaseModel):
    phone: str = Field(max_length=32)


class VerifyForm(PhoneForm):
    otp: str = Field(max_length=16)


class ProfileFields(BaseModel):
    full_name: str | None = Field(default=None, max_length=100, alias='fullName')
    email: str | None = Field(default=None, max_length=200)
    province_id: str | None = Field(default=None, max_length=64, alias='provinceId')
    department_id: str | None = Field(default=None, max_length=64, alias='departmentId')

    model_config = {'populate_by_name': True}


class RegisterSendForm(PhoneForm, ProfileFields):
    pass


class RegisterVerifyForm(VerifyForm, ProfileFields):
    pass


def _error(e: gateway.GatewayAuthError) -> JSONResponse:
    return JSONResponse(status_code=e.status_code, content={'detail': e.message, 'code': e.code})


async def _limited(limiter: RateLimiter, request: Request, key: str) -> JSONResponse | None:
    if await limiter.is_limited(request.app.state.redis, key):
        return _error(gateway.GatewayAuthError('rate_limited'))
    return None


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else 'unknown'


def _otp_timing() -> dict:
    now = int(time.time())
    return {
        'expires_at': now + VIETTEL_OTP_TTL_MINUTES * 60,
        'resend_at': now + VIETTEL_OTP_RESEND_SECONDS,
    }


####################################
# Sign in
####################################


@router.get('/config')
async def get_gateway_login_config():
    return {
        'enabled': True,
        'otp_ttl_minutes': VIETTEL_OTP_TTL_MINUTES,
        'otp_resend_seconds': VIETTEL_OTP_RESEND_SECONDS,
    }


@router.post('/phone/send-otp', dependencies=[Depends(require_login_method)])
async def send_otp(request: Request, form_data: PhoneForm):
    try:
        phone = gateway.normalize_phone(form_data.phone)
        limited = await _limited(send_otp_ip_limiter, request, f'viettel:otp:ip:{_client_ip(request)}')
        limited = limited or await _limited(send_otp_phone_limiter, request, f'viettel:otp:{phone}')
        if limited:
            return limited
        await gateway.send_otp(phone)
    except gateway.GatewayAuthError as e:
        return _error(e)
    return {'phone': phone, **_otp_timing()}


@router.post('/phone/verify-otp', dependencies=[Depends(require_login_method)])
async def verify_otp(
    request: Request,
    response: Response,
    form_data: VerifyForm,
    db: AsyncSession = Depends(get_async_session),
):
    try:
        phone = gateway.normalize_phone(form_data.phone)
        limited = await _limited(verify_otp_phone_limiter, request, f'viettel:verify:{phone}')
        if limited:
            return limited
        session = await gateway.verify_otp(phone, form_data.otp)
    except gateway.GatewayAuthError as e:
        return _error(e)
    return await _sign_in(request, response, db, phone, session)


####################################
# Sign up
####################################


@router.get('/register/provinces')
async def get_provinces(request: Request):
    limited = await _limited(register_options_limiter, request, f'viettel:options:{_client_ip(request)}')
    if limited:
        return limited
    try:
        return await gateway.list_provinces()
    except gateway.GatewayAuthError as e:
        return _error(e)


@router.get('/register/departments')
async def get_departments(request: Request, provinceId: str):
    limited = await _limited(register_options_limiter, request, f'viettel:options:{_client_ip(request)}')
    if limited:
        return limited
    if not provinceId or len(provinceId) > 64:
        return _error(gateway.GatewayAuthError('invalid'))
    try:
        return await gateway.list_departments(provinceId)
    except gateway.GatewayAuthError as e:
        return _error(e)


@router.post('/register/send-otp', dependencies=[Depends(require_login_method)])
async def register_send_otp(request: Request, form_data: RegisterSendForm):
    try:
        phone = gateway.normalize_phone(form_data.phone)
        limited = await _limited(send_otp_ip_limiter, request, f'viettel:otp:ip:{_client_ip(request)}')
        limited = limited or await _limited(send_otp_phone_limiter, request, f'viettel:otp:{phone}')
        if limited:
            return limited
        await gateway.register_send_otp(phone, form_data.model_dump())
    except gateway.GatewayAuthError as e:
        return _error(e)
    return {'phone': phone, **_otp_timing()}


@router.post('/register/verify-otp', dependencies=[Depends(require_login_method)])
async def register_verify_otp(
    request: Request,
    response: Response,
    form_data: RegisterVerifyForm,
    db: AsyncSession = Depends(get_async_session),
):
    try:
        phone = gateway.normalize_phone(form_data.phone)
        limited = await _limited(verify_otp_phone_limiter, request, f'viettel:verify:{phone}')
        if limited:
            return limited
        session = await gateway.register_verify_otp(phone, form_data.otp, form_data.model_dump())
    except gateway.GatewayAuthError as e:
        return _error(e)
    return await _sign_in(request, response, db, phone, session)


####################################
# Session
####################################

PROVIDER = gateway.AUTH_METHOD


async def _get_or_create_user(request: Request, phone: str, profile: dict, db: AsyncSession):
    """The Open WebUI account of a phone number. One account per number; the number is the identity."""
    user = await Users.get_user_by_oauth_sub(PROVIDER, phone, db=db)
    if user:
        return user

    email = f'{phone}@viettel-gateway.local'
    name = profile.get('name') or phone
    try:
        user = await signup_handler(
            request,
            email,
            # No one knows this password: the number is the only way in.
            secrets.token_urlsafe(32),
            name,
            db=db,
            source=PROVIDER,
        )
    except IntegrityError:
        # The same number verified twice at once: the other request created the account.
        user = await Users.get_user_by_oauth_sub(PROVIDER, phone, db=db) or await Users.get_user_by_email(email, db=db)
        if not user:
            raise

    user = await Users.update_user_oauth_by_id(user.id, PROVIDER, phone, db=db) or user
    # The first account is made admin by signup_handler. Everyone else gets the role set for gateway accounts.
    if user.role != 'admin' and user.role != VIETTEL_DEFAULT_ROLE:
        user = await Users.update_user_role_by_id(user.id, VIETTEL_DEFAULT_ROLE, db=db) or user
    if phone in VIETTEL_ADMIN_PHONES and user.role != 'admin':
        user = await Users.update_user_role_by_id(user.id, 'admin', db=db) or user
    return user


async def _sign_in(request: Request, response: Response, db: AsyncSession, phone: str, session: dict):
    profile = session['user']
    user = await _get_or_create_user(request, phone, profile, db)
    await gateway.store_session(user.id, {**session, 'user': {**profile, 'phone': phone}})
    return await create_signin_response(
        request,
        user,
        db,
        response,
        source='oauth',
        auth_time=int(time.time()),
    )
