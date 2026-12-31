import asyncio
import hmac
import json
import logging
import re
import secrets
from collections import Counter
from typing import Any, Literal, Optional
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from open_webui.constants import ERROR_MESSAGES
from open_webui.internal.db import get_async_db
from open_webui.models.automations import Automations
from open_webui.models.config import Config
from open_webui.models.users import Users
from open_webui.models.workflows import (
    CredentialModel,
    WorkflowCredentials,
    WorkflowKeyModel,
    WorkflowKeys,
    WorkflowModel,
    WorkflowRunModel,
    WorkflowRuns,
    WorkflowRunSummary,
    Workflows,
)
from open_webui.utils.auth import get_verified_user
from open_webui.utils.rate_limit import RateLimiter
from open_webui.utils.recurrence import localize_rrule, validate_rrule
from open_webui.utils.workflow_engine import ADDRESS, Execution, WorkflowError, check, clean
from open_webui.utils.workflow_mcp import MCPResponse, check_mcp, describe, tools_of
from open_webui.utils.workflows import (
    RUN_TIMEOUT,
    ServerServices,
    can_receive_webhooks,
    can_schedule,
    can_use_workflows,
    in_background,
    next_run,
    run_stored,
    trigger_of,
)
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

router = APIRouter()

MAX_WORKFLOW_BYTES = 1024 * 1024
MAX_HOOK_BYTES = 1024 * 1024
MAX_MANUAL_RUNS = 5  # of one user at the same time, on this server
MAX_KEYS = 20
WORKFLOW_ID = r'^[\w-]{1,64}$'

hook_limiter = RateLimiter(30, 60)
mcp_limiter = RateLimiter(240, 60)
manual_runs: Counter[str] = Counter()


async def get_workflow_user(user=Depends(get_verified_user)):
    if not await can_use_workflows(user):
        raise HTTPException(403, ERROR_MESSAGES.UNAUTHORIZED)
    return user


async def get_own_workflow(id: str, user) -> WorkflowModel:
    workflow = await Workflows.get(id)
    if not workflow or workflow.user_id != user.id:
        raise HTTPException(404, ERROR_MESSAGES.NOT_FOUND)
    return workflow


# Workflows


class WorkflowData(BaseModel):
    nodes: list[dict] = Field(max_length=200)
    edges: list[dict] = Field(max_length=500)
    template: Optional[str] = None
    settings: dict = {}


class WorkflowForm(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    data: WorkflowData


class WorkflowResponse(BaseModel):
    id: str
    name: str
    data: dict
    is_active: bool
    webhook_token: Optional[str] = None
    next_run_at: Optional[int] = None
    updated_at: int


def respond(workflow: WorkflowModel) -> WorkflowResponse:
    return WorkflowResponse(**workflow.model_dump(include=set(WorkflowResponse.model_fields)))


@router.get('/', response_model=list[WorkflowResponse])
async def get_workflows(user=Depends(get_workflow_user)):
    return [respond(workflow) for workflow in await Workflows.list_by_user(user.id)]


@router.get('/access')
async def get_workflow_access(user=Depends(get_workflow_user)):
    return {'schedule': await can_schedule(user), 'webhook': await can_receive_webhooks(user)}


async def check_triggers(data: dict, user) -> Optional[int]:
    """Whether the workflow can run on its own now. Returns when its schedule next starts it."""
    from open_webui.routers.automations import check_automation_limits

    trigger = trigger_of(data)
    try:
        check(data)
        if trigger.get('mcp'):
            check_mcp(trigger['mcp'])
    except WorkflowError as e:
        raise HTTPException(400, str(e)) from None
    called = trigger.get('webhook') or trigger.get('mcp')
    if not trigger.get('schedule') and not called:
        raise HTTPException(400, 'Thêm lịch chạy, webhook hoặc MCP ở bước kích hoạt trước khi bật luồng.')
    if not await (can_receive_webhooks if called else can_schedule)(user):
        raise HTTPException(403, 'Quản trị viên chưa cho phép tài khoản này chạy luồng tự động.')
    if not trigger.get('schedule'):
        return None
    trigger['schedule'] = localize_rrule(trigger['schedule'], user.timezone)
    try:
        await validate_rrule(trigger['schedule'], tz=user.timezone)
    except ValueError as e:
        raise HTTPException(400, f'Lịch chạy không hợp lệ: {e}') from None
    async with get_async_db() as db:
        await check_automation_limits(None, user, trigger['schedule'], db)
    return await next_run(data, user.timezone)


@router.put('/{id}', response_model=WorkflowResponse)
async def save_workflow(id: str, form_data: WorkflowForm, user=Depends(get_workflow_user)):
    """The id comes from the browser, so sending the same workflow again cannot make a second one."""
    if not re.match(WORKFLOW_ID, id):
        raise HTTPException(400, 'Mã luồng không hợp lệ.')
    data = form_data.data.model_dump()
    if len(json.dumps(data, ensure_ascii=False).encode()) > MAX_WORKFLOW_BYTES:
        raise HTTPException(413, 'Luồng lớn hơn 1 MB. Bỏ bớt dữ liệu ghim.')
    workflow = await Workflows.get(id)
    if workflow and workflow.user_id != user.id:
        raise HTTPException(404, ERROR_MESSAGES.NOT_FOUND)
    # Saving changes what the schedule, webhook and MCP calls run, so a workflow that is on must stay able to run.
    next_run_at = await check_triggers(data, user) if workflow and workflow.is_active else None
    return respond(await Workflows.save(id, user.id, form_data.name.strip(), data, next_run_at))


class ActiveForm(BaseModel):
    active: bool


@router.post('/{id}/active', response_model=WorkflowResponse)
async def set_workflow_active(id: str, form_data: ActiveForm, user=Depends(get_workflow_user)):
    workflow = await get_own_workflow(id, user)
    next_run_at, token = None, workflow.webhook_token
    if form_data.active:
        next_run_at = await check_triggers(workflow.data, user)
        limit = int(await Config.get('automations.max_count') or 0) if user.role != 'admin' else 0
        if limit > 0 and not workflow.is_active:
            async with get_async_db() as db:
                used = await Automations.count_by_user(user.id, db=db) + await Workflows.count_active(user.id)
            if used >= limit:
                raise HTTPException(403, f'Bạn đã dùng hết {limit} lượt tự động hóa được phép bật.')
        if trigger_of(workflow.data).get('webhook'):
            token = token or secrets.token_urlsafe(32)
    await Workflows.set_active(id, form_data.active, next_run_at, token)
    return respond(await get_own_workflow(id, user))


@router.post('/{id}/webhook', response_model=WorkflowResponse)
async def renew_workflow_webhook(id: str, user=Depends(get_workflow_user)):
    """A new address. The old one stops working at once."""
    workflow = await get_own_workflow(id, user)
    await Workflows.set_active(id, workflow.is_active, workflow.next_run_at, secrets.token_urlsafe(32))
    return respond(await get_own_workflow(id, user))


@router.delete('/{id}')
async def delete_workflow(id: str, user=Depends(get_workflow_user)) -> bool:
    await get_own_workflow(id, user)
    await Workflows.delete(id)
    return True


# Runs


class Message(BaseModel):
    role: Literal['user', 'assistant']
    content: str


class RunForm(BaseModel):
    workflow: WorkflowData
    item: Any = None
    messages: list[Message] = Field(default=[], max_length=20)
    until: Optional[str] = None


@router.post('/run')
async def run_workflow(request: Request, form_data: RunForm, user=Depends(get_workflow_user)):
    """Run what the editor holds, saved or not, and stream each step as a line of JSON.

    Nothing is stored. Closing the connection stops the run.
    """
    queue: asyncio.Queue = asyncio.Queue()

    async def report(event: dict):
        await queue.put({'type': 'step', 'step': event})

    try:
        execution = Execution(
            form_data.workflow.model_dump(),
            ServerServices(request.app, user),
            report=report,
            messages=[message.model_dump() for message in form_data.messages],
            until=form_data.until,
            use_pins=True,
        )
    except WorkflowError as e:
        raise HTTPException(400, str(e)) from None
    if manual_runs[user.id] >= MAX_MANUAL_RUNS:
        raise HTTPException(429, f'Bạn đang chạy {MAX_MANUAL_RUNS} luồng cùng lúc. Đợi hoặc dừng bớt một luồng.')

    async def run():
        try:
            async with asyncio.timeout(RUN_TIMEOUT):
                result = await execution.run([clean(form_data.item)])
            await queue.put({'type': 'result', 'answer': '' if form_data.until else result.answer})
        except TimeoutError:
            await queue.put({'type': 'error', 'error': f'Đã dừng vì chạy quá {RUN_TIMEOUT // 60} phút.'})
        except Exception as e:
            if not isinstance(e, WorkflowError):
                log.exception('Workflow run failed')
            await queue.put({'type': 'error', 'error': str(e) or type(e).__name__})
        await queue.put(None)

    async def stream():
        manual_runs[user.id] += 1
        task = asyncio.create_task(run())
        try:
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), 2)
                except TimeoutError:
                    # Sending is how a closed connection shows, so a long step still stops with it.
                    yield '\n'
                    continue
                if message is None:
                    break
                yield json.dumps(message, ensure_ascii=False, default=str) + '\n'
        finally:
            task.cancel()
            manual_runs[user.id] -= 1

    return StreamingResponse(
        stream(),
        media_type='application/x-ndjson',
        headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'},
    )


@router.get('/runs/{run_id}', response_model=WorkflowRunModel)
async def get_workflow_run(run_id: str, user=Depends(get_workflow_user)):
    run = await WorkflowRuns.get(run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(404, ERROR_MESSAGES.NOT_FOUND)
    return run


@router.get('/{id}/runs', response_model=list[WorkflowRunSummary])
async def get_workflow_runs(id: str, user=Depends(get_workflow_user)):
    await get_own_workflow(id, user)
    return await WorkflowRuns.list_by_workflow(id)


@router.delete('/{id}/runs')
async def delete_workflow_runs(id: str, user=Depends(get_workflow_user)) -> bool:
    await get_own_workflow(id, user)
    await WorkflowRuns.delete_by_workflow(id)
    return True


# Credentials


class CredentialForm(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: Literal['bearer', 'header', 'basic', 'query', 'gmail']
    domain: str = Field(min_length=1, max_length=253)
    # A header's or parameter's name, or the user name.
    key: str = Field(default='', max_length=200)
    # Empty when only the name of a saved credential changes.
    value: str = Field(default='', max_length=10_000)


async def save_credential(id: Optional[str], form_data: CredentialForm, user) -> CredentialModel:
    domain = re.sub(r'^https?://', '', form_data.domain.strip().lower()).split('/')[0].split(':')[0].strip('.')
    if not re.fullmatch(r'[\w-]+(\.[\w-]+)+|localhost', domain):
        raise HTTPException(400, 'Nhập tên miền được nhận khóa, ví dụ api.example.com.')
    key, value = form_data.key.strip(), form_data.value.strip()
    if form_data.type == 'gmail':
        domain, value = 'gmail.com', re.sub(r'\s', '', value)
        if value and not ADDRESS.fullmatch(key):
            raise HTTPException(400, 'Nhập địa chỉ Gmail đầy đủ.')
        # Keeps the account's own password, which opens far more than the mailbox, from being stored by mistake.
        if value and not re.fullmatch(r'[A-Za-z]{16}', value):
            raise HTTPException(400, 'Mật khẩu ứng dụng gồm 16 chữ cái. Không dùng mật khẩu đăng nhập Google.')
    if form_data.type == 'header' and value and not re.fullmatch(r"[\w!#$%&'*+.^`|~-]+", key, re.A):
        raise HTTPException(400, 'Tên header không hợp lệ.')
    if form_data.type != 'bearer' and value and not key:
        raise HTTPException(400, 'Nhập tên đi kèm khóa này.')
    if re.search(r'[\r\n\0]', key + value):
        raise HTTPException(400, 'Khóa không được chứa xuống dòng.')
    if not value:
        saved = next((c for c in await WorkflowCredentials.list_by_user(user.id) if c.id == id), None)
        if not saved or saved.type != form_data.type or saved.domain != domain or key:
            # Otherwise a borrowed session could send a stored key to a server of its own.
            raise HTTPException(400, 'Nhập giá trị khóa. Chỉ đổi tên gợi nhớ mới không cần nhập lại khóa.')
    secret = {'name': key, 'value': value} if value else None
    credential = await WorkflowCredentials.save(id, user.id, form_data.name.strip(), form_data.type, domain, secret)
    if not credential:
        raise HTTPException(404, ERROR_MESSAGES.NOT_FOUND)
    return credential


@router.get('/credentials', response_model=list[CredentialModel])
async def get_credentials(user=Depends(get_workflow_user)):
    return await WorkflowCredentials.list_by_user(user.id)


@router.post('/credentials', response_model=CredentialModel)
async def create_credential(form_data: CredentialForm, user=Depends(get_workflow_user)):
    return await save_credential(None, form_data, user)


@router.post('/credentials/{id}', response_model=CredentialModel)
async def update_credential(id: str, form_data: CredentialForm, user=Depends(get_workflow_user)):
    return await save_credential(id, form_data, user)


@router.delete('/credentials/{id}')
async def delete_credential(id: str, user=Depends(get_workflow_user)) -> bool:
    await WorkflowCredentials.delete(id, user.id)
    return True


# MCP


class KeyForm(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@router.get('/mcp/connection')
async def get_mcp_connection(request: Request, user=Depends(get_workflow_user)):
    """Where AI apps connect, the keys they sign in with, and the workflows they find there."""
    tools = tools_of(await Workflows.list_by_user(user.id))
    return {
        # The browser picks: behind a proxy the server may not know the address people use.
        'site': (await Config.get('webui.url') or '').rstrip('/'),
        'server': str(request.base_url).rstrip('/'),
        'path': '/api/v1/workflows/mcp',
        'allowed': await can_receive_webhooks(user),
        'keys': await WorkflowKeys.list_by_user(user.id),
        'tools': [
            {'id': workflow.id, 'name': name, 'title': workflow.name, 'description': describe(name, workflow).description}
            for name, workflow in tools.items()
        ],
    }


@router.post('/mcp/keys')
async def create_mcp_key(form_data: KeyForm, user=Depends(get_workflow_user)):
    if not await can_receive_webhooks(user):
        raise HTTPException(403, 'Quản trị viên chưa cho phép tài khoản này nhận yêu cầu từ bên ngoài.')
    if len(await WorkflowKeys.list_by_user(user.id)) >= MAX_KEYS:
        raise HTTPException(400, f'Mỗi tài khoản có tối đa {MAX_KEYS} khóa. Xóa bớt khóa không còn dùng.')
    model, key = await WorkflowKeys.create(user.id, form_data.name.strip() or 'MCP')
    return JSONResponse({**model.model_dump(), 'key': key}, headers={'Cache-Control': 'no-store'})


@router.delete('/mcp/keys/{id}')
async def delete_mcp_key(id: str, user=Depends(get_workflow_user)) -> bool:
    await WorkflowKeys.delete(id, user.id)
    return True


@router.post('/mcp')
async def serve_mcp(request: Request):
    """The MCP server of whoever the key belongs to. A session of the site does not open it."""
    scheme, _, key = request.headers.get('authorization', '').partition(' ')
    user_id = await WorkflowKeys.use(key.strip()) if scheme.lower() == 'bearer' and key.strip() else None
    if not user_id or not await can_receive_webhooks(await Users.get_user_by_id(user_id)):
        raise HTTPException(401, 'Khóa MCP không hợp lệ.', headers={'WWW-Authenticate': 'Bearer'})
    if await mcp_limiter.is_limited(getattr(request.app.state, 'redis', None), f'workflow-mcp:{user_id}'):
        raise HTTPException(429)
    return MCPResponse(request.app, user_id)


# Webhook


async def read_hook(request: Request) -> dict:
    """The request as an item. Sign-in headers stay out: they are this site's, not the workflow's."""
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_HOOK_BYTES:
            raise HTTPException(413, 'Body lớn hơn 1 MB.')
    text = bytes(body).decode('utf-8', errors='replace')
    if request.headers.get('content-type', '').startswith('application/x-www-form-urlencoded'):
        parsed = {key: values[0] if len(values) == 1 else values for key, values in parse_qs(text).items()}
    else:
        try:
            parsed = json.loads(text) if text.strip() else {}
        except ValueError:
            parsed = text
    hidden = {'authorization', 'proxy-authorization', 'cookie'}
    return clean(
        {
            'method': request.method,
            'headers': {k: v for k, v in request.headers.items() if k not in hidden},
            'query': dict(request.query_params),
            'body': parsed,
        }
    )


@router.api_route('/hooks/{id}/{token}', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'])
async def receive_workflow_webhook(request: Request, id: str, token: str):
    """Public: the token in the address is the credential."""
    workflow = await Workflows.get(id)
    if not workflow or not hmac.compare_digest((workflow.webhook_token or '').encode(), token.encode()):
        raise HTTPException(404, ERROR_MESSAGES.NOT_FOUND)
    webhook = trigger_of(workflow.data).get('webhook')
    owner = await Users.get_user_by_id(workflow.user_id)
    if not workflow.webhook_token or not webhook or not await can_receive_webhooks(owner):
        raise HTTPException(404, ERROR_MESSAGES.NOT_FOUND)
    if request.method != (webhook.get('method') or 'POST'):
        raise HTTPException(405)
    if not workflow.is_active:
        raise HTTPException(409, 'Workflow is off')
    if await hook_limiter.is_limited(getattr(request.app.state, 'redis', None), f'workflow-hook:{id}'):
        raise HTTPException(429)

    item = await read_hook(request)
    headers = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}
    if webhook.get('respond') != 'end':
        in_background(run_stored(request.app, workflow, 'webhook', item))
        return JSONResponse({'status': 'accepted'}, status_code=202, headers=headers)
    run_id, items = await run_stored(request.app, workflow, 'webhook', item)
    if items is None:
        # The reason is in the run, for the owner. Whoever calls the address may be anyone.
        return JSONResponse({'status': 'error', 'run_id': run_id}, status_code=500, headers=headers)
    result = clean(items[0] if len(items) == 1 else items)
    # Never as HTML: this address shares its origin with the signed-in app.
    if isinstance(result, str):
        return PlainTextResponse(result, headers=headers)
    return JSONResponse(result, headers=headers)
