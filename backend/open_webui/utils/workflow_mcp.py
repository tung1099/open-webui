"""Workflows as MCP tools, so that Claude, Cursor and other AI apps can call them.

A workflow is a tool while it is on and its trigger has `mcp`: {description, message?, fields?}. Without `fields`
the tool takes one text, which starts the workflow as a typed message does. With them it starts from an object.
"""

import asyncio
import re
import unicodedata
from collections import Counter
from typing import Any

import mcp_types as types
from jsonschema import Draft202012Validator
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from open_webui.models.workflows import WorkflowModel, WorkflowRuns, Workflows
from open_webui.utils.workflow_engine import WorkflowError, clean
from open_webui.utils.workflows import in_background, run_stored, trigger_of
from starlette.responses import Response

SERVER = 'agent-workspace'
MAX_CALLS = 5  # of one user at the same time, on this server. Also what ends a workflow that calls itself.
MAX_CALL_BYTES = 1024 * 1024
MAX_FIELDS = 20
MAX_ANSWER_CHARS = 100_000
TYPES: dict[str, tuple[str, Any]] = {'text': ('string', ''), 'number': ('number', None), 'flag': ('boolean', False)}

calls: Counter[str] = Counter()


def check_mcp(settings: dict) -> None:
    if not str(settings.get('description') or '').strip():
        raise WorkflowError('Viết mô tả ở phần MCP để ứng dụng AI biết khi nào nên gọi luồng này.')
    names = [field.get('name') or '' for field in settings.get('fields') or []]
    if len(names) > MAX_FIELDS:
        raise WorkflowError(f'Phần MCP nhận tối đa {MAX_FIELDS} dữ liệu đầu vào.')
    wrong = next((name for name in names if not re.fullmatch(r'[A-Za-z_]\w{0,63}', name, re.A)), None)
    if wrong is not None:
        raise WorkflowError(
            f'Tên đầu vào MCP “{wrong}” không hợp lệ. Dùng chữ không dấu, số và dấu gạch dưới, bắt đầu bằng chữ.'
            if wrong
            else 'Đặt tên cho mọi đầu vào MCP.'
        )
    if len(set(names)) < len(names):
        raise WorkflowError('Các đầu vào MCP phải có tên khác nhau.')


def tools_of(workflows: list[WorkflowModel]) -> dict[str, WorkflowModel]:
    """The workflows that can be called now, by tool name."""
    found: dict[str, WorkflowModel] = {}
    for workflow in workflows:
        if not workflow.is_active or not trigger_of(workflow.data).get('mcp'):
            continue
        plain = unicodedata.normalize('NFD', workflow.name.lower().replace('đ', 'd'))
        # Apps put the server's name in front, and models take names of 64 characters.
        base = re.sub(r'[^a-z0-9]+', '_', re.sub(r'[\u0300-\u036f]', '', plain)).strip('_')[:36].strip('_') or 'agent'
        name, number = base, 2
        while name in found:
            name, number = f'{base}_{number}', number + 1
        found[name] = workflow
    return found


def describe(name: str, workflow: WorkflowModel) -> types.Tool:
    settings = trigger_of(workflow.data)['mcp']
    properties, required = {}, []
    for field in settings.get('fields') or []:
        properties[field['name']] = {'type': TYPES[field.get('type') or 'text'][0]}
        if field.get('note'):
            properties[field['name']]['description'] = field['note']
        if not field.get('optional'):
            required.append(field['name'])
    if not properties:
        note = settings.get('message') or 'Nội dung gửi vào Agent. Để trống nếu không cần.'
        properties = {'message': {'type': 'string', 'description': note}}
    return types.Tool(
        name=name,
        title=workflow.name,
        description=settings.get('description') or workflow.name,
        input_schema={
            'type': 'object',
            'properties': properties,
            'required': required,
            'additionalProperties': False,
        },
    )


def item_of(tool: types.Tool, workflow: WorkflowModel, arguments: dict) -> Any:
    """What the workflow starts from."""
    if problem := next(iter(Draft202012Validator(tool.input_schema).iter_errors(arguments)), None):
        raise WorkflowError(f'Đầu vào không hợp lệ: {problem.message[:300]}')
    trigger = trigger_of(workflow.data)
    if fields := trigger['mcp'].get('fields'):
        # A step that reads an input left out finds it empty instead of missing.
        return clean({f['name']: arguments.get(f['name'], TYPES[f.get('type') or 'text'][1]) for f in fields})
    return clean(arguments.get('message') or '') or trigger.get('message') or {'trigger': 'mcp'}


async def call(app, user_id: str, name: str, arguments: dict, progress) -> types.CallToolResult:
    """Run a workflow and answer with its result, or with the reason it failed: the caller holds the owner's key."""

    def answer(text: str, failed: bool = False) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type='text', text=text)], is_error=failed)

    workflow = tools_of(await Workflows.list_by_user(user_id)).get(name)
    if not workflow:
        return answer('Không có Agent này, hoặc Agent đang tắt. Tải lại danh sách công cụ.', True)
    if calls[user_id] >= MAX_CALLS:
        return answer(f'Đang có {MAX_CALLS} Agent chạy cùng lúc qua MCP. Đợi một Agent chạy xong rồi gọi lại.', True)
    try:
        item = item_of(describe(name, workflow), workflow, arguments)
    except WorkflowError as e:
        return answer(str(e), True)

    calls[user_id] += 1
    task = in_background(run_stored(app, workflow, 'mcp', item, progress))
    try:
        # Shielded, so that an app that hangs up stops the run once, and the run can still record that.
        run_id, _ = await asyncio.shield(task)
    except asyncio.CancelledError:
        task.cancel()
        raise
    finally:
        calls[user_id] -= 1
    run = await WorkflowRuns.get(run_id)
    if not run or run.error:
        return answer(f'Agent “{workflow.name}” bị lỗi: {run.error if run else "không còn lượt chạy này."}', True)
    text = run.answer or ''
    if len(text) > MAX_ANSWER_CHARS:
        text = text[:MAX_ANSWER_CHARS] + '\n\n[Kết quả dài hơn, phần còn lại nằm trong lượt chạy của Agent.]'
    return answer(text)


class MCPResponse(Response):
    """Serves one request of the protocol. Nothing is kept between requests, so any server can answer the next."""

    def __init__(self, app, user_id: str):
        super().__init__()
        self.app, self.user_id = app, user_id

    async def __call__(self, scope, receive, send) -> None:
        async def list_tools(context, params) -> types.ListToolsResult:
            tools = tools_of(await Workflows.list_by_user(self.user_id))
            return types.ListToolsResult(tools=[describe(name, workflow) for name, workflow in tools.items()])

        async def call_tool(context, params: types.CallToolRequestParams) -> types.CallToolResult:
            done = 0

            async def progress(event: dict) -> None:
                nonlocal done
                if event['status'] == 'running':
                    await context.session.report_progress(done, message=str(event.get('label') or '')[:200])
                    done += 1

            return await call(self.app, self.user_id, params.name, params.arguments or {}, progress)

        server = Server(SERVER, title='Agent Workspace', on_list_tools=list_tools, on_call_tool=call_tool)
        manager = StreamableHTTPSessionManager(server, stateless=True, max_request_body_size=MAX_CALL_BYTES)
        async with manager.run():
            await manager.handle_request(scope, receive, send)

