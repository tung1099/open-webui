"""Connects the workflow engine to this server: models, tools, HTTP, the code sandbox and stored runs."""

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlencode, urlsplit

import aiohttp
from aiohttp import BasicAuth
from fastapi import HTTPException
from open_webui.models.config import Config
from open_webui.models.workflows import WorkflowCredentials, WorkflowModel, WorkflowRuns, Workflows
from open_webui.utils import workflow_mail
from open_webui.utils.access_control import has_permission
from open_webui.utils.auth import get_verified_user_by_id, is_verified_user
from open_webui.utils.recurrence import next_run_ns
from open_webui.utils.workflow_engine import (
    MAX_TRACE_EVENTS,
    Execution,
    Refused,
    WorkflowError,
    fit_arguments,
    to_text,
)

log = logging.getLogger(__name__)

RUN_TIMEOUT = 3600
HTTP_TIMEOUT = 120
HTTP_MAX_BYTES = 10 * 1024 * 1024
MCP_TIMEOUT = 600
MCP_MAX_CHARS = 10_000_000
MCP_PREFIX = 'server:mcp:'
CODE_MAX_MEMORY = 256 * 1024 * 1024
STORED_TRACE_CHARS = 5_000_000

# asyncio keeps only weak references to tasks.
_background: set[asyncio.Task] = set()


def in_background(coroutine) -> asyncio.Task:
    task = asyncio.create_task(coroutine)
    _background.add(task)
    task.add_done_callback(_background.discard)
    return task


# Who may do what


async def can_use_workflows(user) -> bool:
    """The gate Agent Workspace has in the browser."""
    return is_verified_user(user) and (
        user.role == 'admin' or await has_permission(user.id, 'workspace.skills', await Config.get('user.permissions'))
    )


async def can_schedule(user) -> bool:
    config = await Config.get_many('automations.enable', 'user.permissions')
    return (
        bool(config.get('automations.enable'))
        and await can_use_workflows(user)
        and (
            user.role == 'admin' or await has_permission(user.id, 'features.automations', config.get('user.permissions'))
        )
    )


async def can_receive_webhooks(user) -> bool:
    return bool(await Config.get('automations.webhooks.enable')) and await can_schedule(user)


# Triggers


def trigger_of(data: dict) -> dict:
    """The settings of the trigger step: {schedule?: rrule, webhook?: {method, respond}, mcp?, message?}."""
    return next((n['data'] for n in data.get('nodes', []) if n.get('data', {}).get('kind') == 'input'), {})


async def next_run(data: dict, timezone: str | None) -> int | None:
    rrule = trigger_of(data).get('schedule')
    return await next_run_ns(rrule, tz=timezone) if rrule else None


# What steps reach


class ServerServices:
    """Everything a step does runs as the workflow's owner, with the owner's own access."""

    def __init__(self, app, user):
        self.app, self.user = app, user

    async def _request(self):
        from open_webui.models.auths import Auths
        from open_webui.utils.auth import create_token
        from open_webui.utils.automations import _build_request

        # The owner may be archived while a long workflow runs.
        user = await get_verified_user_by_id(self.user.id)
        auth = await Auths.get_auth_by_id(self.user.id) if user else None
        if not auth:
            raise WorkflowError('Tài khoản sở hữu luồng không còn quyền chạy.')
        from datetime import timedelta

        token = create_token(
            data={'id': user.id, 'typ': 'automation', 'session_stamp': auth.session_stamp},
            expires_delta=timedelta(hours=1),
        )
        return await _build_request(self.app, token=token)

    async def complete(self, body: dict) -> dict:
        from open_webui.utils.middleware import get_response_data

        try:
            response = await self.app.state.CHAT_COMPLETION_HANDLER(
                await self._request(), {**body, 'stream': False}, user=self.user
            )
        except HTTPException as e:
            raise WorkflowError(f'Model báo lỗi: {to_text(e.detail)[:1000]}') from None
        _, data = get_response_data(response)
        if not isinstance(data, dict):
            raise WorkflowError('Model trả về dữ liệu không đọc được.')
        if error := data.get('error') or (data.get('detail') if not data.get('choices') else None):
            message = error.get('message') or error.get('detail') if isinstance(error, dict) else error
            raise WorkflowError(f'Model báo lỗi: {to_text(message or error)[:1000]}')
        message = (data.get('choices') or [{}])[0].get('message') or {}
        content = message.get('content')
        if isinstance(content, list):
            content = ''.join(part.get('text') or '' for part in content if isinstance(part, dict))
        return {'content': content, 'tool_calls': message.get('tool_calls'), 'usage': data.get('usage')}

    async def _tool_context(self) -> dict:
        from open_webui.utils.oauth import get_system_oauth_token

        request = await self._request()
        return {
            '__user__': self.user.model_dump(),
            '__request__': request,
            '__metadata__': {},
            '__event_emitter__': None,
            '__event_call__': None,
            '__oauth_token__': await get_system_oauth_token(request, self.user),
        }

    async def _connect_mcp(self, id: str, extra: dict) -> tuple:
        """The connected client of an MCP server the owner may use, and the specs of its tools."""
        from open_webui.utils.tools import connect_mcp_server

        server = id.removeprefix(MCP_PREFIX)
        try:
            connected = await connect_mcp_server(extra['__request__'], server, self.user, extra)
        except HTTPException:
            raise WorkflowError(
                f'Máy chủ MCP “{server}” cần bạn đăng nhập. Kết nối máy chủ này trong khung chat rồi chạy lại.'
            ) from None
        except Exception as e:
            # The message can hold the address, and with it a key.
            log.debug('Workflow could not reach MCP server %s', server, exc_info=True)
            while isinstance(e, BaseExceptionGroup):
                e = e.exceptions[0]
            status = getattr(getattr(e, 'response', None), 'status_code', None)
            raise WorkflowError(
                f'Không kết nối được máy chủ MCP “{server}” ({f"HTTP {status}" if status else type(e).__name__}). '
                'Kiểm tra địa chỉ và khóa.'
            ) from None
        if not connected:
            raise WorkflowError(
                f'Không dùng được máy chủ MCP “{server}”. Máy chủ đã bị xóa, bị tắt hoặc bạn chưa có quyền.'
            )
        return connected

    @asynccontextmanager
    async def mcp(self, server: str) -> AsyncIterator[Callable[[str, dict], Awaitable[Any]]]:
        client, schemas = None, {}

        async def call(tool: str, arguments: dict) -> Any:
            nonlocal client, schemas
            if not await get_verified_user_by_id(self.user.id):
                raise WorkflowError('Tài khoản sở hữu luồng không còn quyền chạy.')
            # Connecting here lets the step's retries and error settings cover it.
            if not client:
                client, specs = await self._connect_mcp(server, await self._tool_context())
                schemas = {spec['name']: spec.get('parameters') or {} for spec in specs}
            if tool not in schemas:
                raise Refused(f'Máy chủ MCP không còn công cụ “{tool}”. Chọn lại công cụ.')
            arguments = fit_arguments(arguments, schemas[tool])
            try:
                async with asyncio.timeout(MCP_TIMEOUT):
                    result = await client.call_tool_raw(tool, arguments)
            except TimeoutError:
                raise WorkflowError(f'Công cụ “{tool}” không trả lời trong {MCP_TIMEOUT // 60} phút.') from None
            except Exception as e:
                log.debug('MCP tool %s failed', tool, exc_info=True)
                raise WorkflowError(f'Không gọi được công cụ “{tool}”: {str(e)[:500] or type(e).__name__}') from None
            return read_mcp_result(tool, result)

        try:
            yield call
        finally:
            if client:
                await client.disconnect()

    async def load_tools(self, ids: list[str]) -> dict[str, dict]:
        from open_webui.utils.middleware import process_tool_result  # noqa: F401  (loaded before tools need it)
        from open_webui.utils.tools import call_tool_source, get_tools

        extra = await self._tool_context()
        request = extra['__request__']

        def caller(source: dict):
            async def call(arguments: dict):
                if not await get_verified_user_by_id(self.user.id):
                    raise WorkflowError('Tài khoản sở hữu luồng không còn quyền chạy.')
                return await call_tool_source(request, self.user, source, arguments, extra, {})

            return call

        def local(function: Callable):
            async def call(arguments: dict):
                result = await function(**arguments)
                return result[0] if isinstance(result, tuple) else result

            return call

        tools: dict[str, dict] = {}
        for id in ids:
            if id.startswith(MCP_PREFIX):
                server = id.removeprefix(MCP_PREFIX)
                client, specs = await self._connect_mcp(id, extra)
                await client.disconnect()
                for spec in specs:
                    name = re.sub(r'[^a-zA-Z0-9_-]', '_', f'{server}_{spec["name"]}')
                    source = {'type': 'mcp', 'server_id': server, 'name': spec['name']}
                    tools[name] = {'spec': {**spec, 'name': name}, 'call': caller(source)}
                continue
            found = await get_tools(request, [id], self.user, extra)
            if not found:
                raise WorkflowError(f'Không dùng được công cụ “{id}”. Công cụ đã bị xóa, bị tắt hoặc bạn chưa có quyền.')
            for name, tool in found.items():
                if name in tools:
                    name = f'{re.sub(r"[^a-zA-Z0-9_-]", "_", id)}_{name}'
                tools[name] = {'spec': {**tool['spec'], 'name': name}, 'call': local(tool['callable'])}
        return tools

    async def http(self, request: dict, credential: str | None) -> dict:
        from open_webui.env import AIOHTTP_CLIENT_SESSION_SSL
        from open_webui.retrieval.web.utils import get_ssrf_safe_session, validate_url

        url, headers = request['url'], dict(request['headers'])
        host = (urlsplit(url).hostname or '').lower() if '://' in url else ''
        if credential:
            url = await self._sign(credential, url, host, headers)
        try:
            await asyncio.to_thread(validate_url, url)
        except ValueError:
            raise WorkflowError(
                f'Không gọi được địa chỉ này: {host or "thiếu http:// hoặc https://"}. '
                'Kiểm tra lại URL. Máy chủ chặn địa chỉ nội bộ trừ khi quản trị viên cho phép.'
            ) from None
        try:
            # Checks the address again on connecting, so a name cannot turn into an internal one in between.
            async with (
                get_ssrf_safe_session(store_cookies=False) as session,
                session.request(
                    request['method'],
                    url,
                    data=request['body'].encode() if request['body'] is not None else None,
                    headers=headers,
                    ssl=AIOHTTP_CLIENT_SESSION_SSL,
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT),
                ) as response,
            ):
                body = bytearray()
                async for chunk in response.content.iter_chunked(64 * 1024):
                    body.extend(chunk)
                    if len(body) > HTTP_MAX_BYTES:
                        raise WorkflowError(f'Phản hồi lớn hơn {HTTP_MAX_BYTES // 1024 // 1024} MB.')
                if 300 <= response.status < 400 and (target := response.headers.get('Location')):
                    raise WorkflowError(f'HTTP {response.status}: địa chỉ chuyển hướng tới {target[:300]}. Dùng địa chỉ đó.')
                return {'status': response.status, 'text': _decode(bytes(body), response)}
        except TimeoutError:
            raise WorkflowError(f'{host} không trả lời trong {HTTP_TIMEOUT} giây.') from None
        except (aiohttp.ClientError, ValueError) as e:
            # The message of a client error can hold the address, and with it a key.
            log.debug('Workflow request to %s failed: %s', host, type(e).__name__)
            raise WorkflowError(f'Không kết nối được tới {host} ({type(e).__name__}).') from None

    async def _sign(self, credential: str, url: str, host: str, headers: dict) -> str:
        secret = await WorkflowCredentials.get_secret(credential, self.user.id)
        if not secret:
            raise WorkflowError('Không đọc được khóa đã chọn cho bước này. Chọn hoặc nhập lại khóa.')
        if secret['type'] == 'gmail':
            raise WorkflowError('Khóa Gmail chỉ dùng được ở bước Đọc email và Gửi email.')
        domain = secret['domain']
        if host != domain and not host.endswith(f'.{domain}'):
            raise WorkflowError(f'Khóa này chỉ được gửi tới {domain}, không gửi tới {host or "địa chỉ này"}.')
        name, value = secret.get('name') or '', secret['value']
        if secret['type'] == 'query':
            base, mark, fragment = url.partition('#')
            return f'{base}{"&" if "?" in base else "?"}{urlencode({name: value})}{mark}{fragment}'
        header, value = {
            'bearer': ('Authorization', f'Bearer {value}'),
            'basic': ('Authorization', BasicAuth(name, value, 'utf-8').encode()),
            'header': (name, value),
        }[secret['type']]
        for other in [key for key in headers if key.lower() == header.lower()]:
            del headers[other]
        headers[header] = value
        return url

    async def _mailbox(self, credential: str | None) -> tuple[str, str]:
        if not credential:
            mine = [c.id for c in await WorkflowCredentials.list_by_user(self.user.id) if c.type == 'gmail']
            if len(mine) != 1:
                raise Refused(
                    'Chọn hộp thư cho bước này.' if mine else 'Chưa có hộp thư. Mở Khóa truy cập và thêm khóa loại Gmail.'
                )
            credential = mine[0]
        secret = await WorkflowCredentials.get_secret(credential, self.user.id)
        if not secret or secret['type'] != 'gmail':
            raise Refused('Không đọc được khóa Gmail đã chọn cho bước này. Chọn hoặc nhập lại khóa.')
        return secret['name'], secret['value']

    async def read_mail(self, query: str, limit: int, credential: str | None) -> tuple[list[dict], int]:
        address, password = await self._mailbox(credential)
        return await asyncio.to_thread(workflow_mail.read_mail, address, password, query, limit)

    async def send_mail(self, mail: dict, credential: str | None) -> list[str]:
        address, password = await self._mailbox(credential)
        to = mail['to'] or [address]
        word = re.sub(r'[\\/:*?"<>|]+', '-', mail['subject'])[:120].strip(' .') + '.docx' if mail['word'] else None
        await asyncio.to_thread(workflow_mail.send_mail, address, password, to, mail['subject'], mail['text'], word)
        return to

    async def code(self, code: str, inputs: dict, prints: list[str]) -> Any:
        from pydantic_monty import AsyncMonty, MontyError

        timeout = float(await Config.get('automations.code_timeout') or 30)
        try:
            async with (
                AsyncMonty() as pool,
                pool.checkout(limits={'max_feed_duration_secs': timeout, 'max_memory': CODE_MAX_MEMORY}) as session,
            ):
                value = await session.feed_run(
                    code, inputs=inputs, external_lookup={}, print_callback=lambda _stream, text: prints.append(text)
                )
        except MontyError as e:
            raise WorkflowError(f'Mã báo lỗi: {str(e)[-2000:]}') from None
        return json.loads(json.dumps(value, default=str))

    async def subflow(self, id: str, items: list, depth: int) -> list:
        workflow = await Workflows.get(id)
        if not workflow or workflow.user_id != self.user.id:
            raise WorkflowError('Không tìm thấy luồng con. Chọn lại luồng.')
        try:
            result = await Execution(workflow.data, self, depth=depth).run(items)
        except WorkflowError as e:
            raise WorkflowError(f'Luồng con “{workflow.name}”: {e}') from None
        return result.items


def read_mcp_result(tool: str, result: dict) -> Any:
    """What a tool answered: its data when it sends data, otherwise its text."""
    content = result.get('content') or []
    text = '\n'.join(part.get('text') or '' for part in content if part.get('type') == 'text')
    if result.get('isError'):
        raise WorkflowError(f'Công cụ “{tool}” báo lỗi: {text[:2000] or "không rõ lý do"}')
    data = result.get('structuredContent')
    if data is not None:
        # Python servers wrap what is not an object this way.
        value = data['result'] if isinstance(data, dict) and data.keys() == {'result'} else data
    elif not text and content:
        raise WorkflowError(f'Công cụ “{tool}” trả về ảnh hoặc tệp. Luồng chỉ nhận được chữ và JSON.')
    else:
        value = text
    if len(to_text(value)) > MCP_MAX_CHARS:
        raise WorkflowError(f'Kết quả của công cụ “{tool}” lớn hơn {MCP_MAX_CHARS // 1_000_000} triệu ký tự.')
    return value


def _decode(body: bytes, response: aiohttp.ClientResponse) -> str:
    try:
        return body.decode(response.charset or 'utf-8', errors='replace')
    except LookupError:
        return body.decode('utf-8', errors='replace')


# Stored runs


class Trace:
    """The events of a run, within what one database row should hold."""

    def __init__(self):
        self.events: list[dict] = []
        self.size = 0

    async def add(self, event: dict) -> None:
        if event['status'] == 'running' or len(self.events) >= MAX_TRACE_EVENTS and not event.get('error'):
            return
        size = len(json.dumps(event, ensure_ascii=False, default=str))
        if self.size + size > STORED_TRACE_CHARS:
            event = {k: v for k, v in event.items() if k not in ('received', 'result', 'input', 'calls', 'logs')}
            event['truncated'] = True
        else:
            self.size += size
        self.events.append(event)


async def run_stored(
    app, workflow: WorkflowModel, trigger: str, item: Any, watch: Callable[[dict], Awaitable[None]] | None = None
) -> tuple[str, list | None]:
    """Run a saved workflow outside the editor. Returns the run's id, and its result unless it failed."""
    from open_webui.socket.main import sio
    from open_webui.utils.automations import run_slot

    run_id = await WorkflowRuns.start(workflow, trigger, item)
    room = f'user:{workflow.user_id}'
    trace, answer, items, error = Trace(), None, None, None

    async def report(event: dict) -> None:
        await trace.add(event)
        if watch:
            await watch(event)

    try:
        async with asyncio.timeout(RUN_TIMEOUT), run_slot():
            user = await get_verified_user_by_id(workflow.user_id)
            if not await (can_receive_webhooks if trigger in ('webhook', 'mcp') else can_schedule)(user):
                raise WorkflowError('Chủ luồng không còn quyền chạy tự động.')
            await sio.emit('workflow:run', {'id': run_id, 'workflow_id': workflow.id, 'status': 'running'}, room=room)
            result = await Execution(workflow.data, ServerServices(app, user), report=report).run([item])
            answer, items = result.answer, result.items if result.reached else []
    except TimeoutError:
        error = f'Đã dừng vì chạy quá {RUN_TIMEOUT // 60} phút.'
    except asyncio.CancelledError:
        reason = 'Ứng dụng gọi đã ngắt kết nối, hoặc máy chủ dừng' if trigger == 'mcp' else 'Máy chủ dừng'
        await asyncio.shield(WorkflowRuns.finish(run_id, trace.events, None, f'{reason} trong lúc luồng đang chạy.'))
        raise
    except Exception as e:
        if not isinstance(e, WorkflowError):
            log.exception('Workflow %s failed', workflow.id)
        error = str(e) or type(e).__name__
    await WorkflowRuns.finish(run_id, trace.events, answer, error)
    status = 'error' if error else 'success'
    # Over MCP the caller is told instead.
    if error and trigger != 'mcp':
        await _notify_failure(workflow, run_id, error)
    await sio.emit('workflow:run', {'id': run_id, 'workflow_id': workflow.id, 'status': status}, room=room)
    if error and trigger != 'error':
        await _run_error_workflow(app, workflow, run_id, trigger, error)
    return run_id, None if error else items


async def _notify_failure(workflow: WorkflowModel, run_id: str, error: str) -> None:
    """Tell the owner in their inbox, once until the workflow works again."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.notifications import emit_changes, insert_notifications

    runs = await WorkflowRuns.list_by_workflow(workflow.id)
    before = next((run for run in runs if run.id != run_id and run.status != 'running'), None)
    if before and before.status == 'error':
        return
    try:
        async with get_async_db_context() as db:
            told = await insert_notifications(
                recipients={workflow.user_id: 'system.announcement'},
                event_key=f'workflow_run:{run_id}',
                data={'message': f'Agent “{workflow.name}” chạy tự động bị lỗi: {error}'[:2000]},
                db=db,
            )
            await db.commit()
        await emit_changes(told)
    except Exception:
        log.exception('Could not notify the owner of workflow %s', workflow.id)


async def _run_error_workflow(app, workflow: WorkflowModel, run_id: str, trigger: str, error: str) -> None:
    id = (workflow.data.get('settings') or {}).get('errorWorkflow')
    handler = await Workflows.get(id) if id else None
    if handler and handler.user_id == workflow.user_id:
        failure = {
            'workflow': {'id': workflow.id, 'name': workflow.name},
            'run': {'id': run_id, 'trigger': trigger, 'error': error},
        }
        in_background(run_stored(app, handler, 'error', failure))


async def run_due_workflows(app) -> None:
    import time
    from datetime import datetime

    for workflow in await Workflows.claim_due(time.time_ns()):
        message = trigger_of(workflow.data).get('message')
        item = message or {'trigger': 'schedule', 'timestamp': datetime.now().astimezone().isoformat(timespec='seconds')}
        in_background(run_stored(app, workflow, 'schedule', item))
