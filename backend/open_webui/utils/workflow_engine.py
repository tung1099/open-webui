"""Runs Agent Workspace workflows: a graph of steps that pass lists of JSON items along its edges.

No database or network here. Everything a step reaches outside the graph goes through `Services`.
Messages are Vietnamese, like the workspace that shows them.
"""

import asyncio
import json
import math
import re
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from jsonschema import Draft202012Validator, SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable

KINDS = {
    'input',
    'ai',
    'skill',
    'http',
    'code',
    'if',
    'switch',
    'filter',
    'set',
    'list',
    'merge',
    'loop',
    'wait',
    'subflow',
    'mail',
    'sendmail',
    'mcp',
    'stop',
    'output',
    'note',
}
MAX_NODES = 200
MAX_EDGES = 500
MAX_STEPS = 5000  # step runs in one execution, loops included
MAX_ITEMS = 10_000
MAX_TOOL_ROUNDS = 10
MAX_DEPTH = 5  # workflows calling workflows
MAX_MAILS = 200  # read by one step
MAX_RECIPIENTS = 20
ADDRESS = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(\.[\w-]+)+", re.A)
MAX_TRACE_CHARS = 200_000  # per field of a trace event
MAX_TRACE_EVENTS = 500


class WorkflowError(Exception):
    """A problem to show to the person who built the workflow."""


class Refused(WorkflowError):
    """Trying the same thing again cannot help, so the step does not."""


class Halted(WorkflowError):
    """A stop step. Unlike other failures, no step setting can carry on after it."""


class _Reached(Exception):
    """The step a partial run was asked for has finished."""


# Expressions


@dataclass
class Scope:
    item: Any
    index: int = 0
    items: list = field(default_factory=list)
    # The latest output of each step, by its name.
    nodes: dict[str, list] = field(default_factory=dict)
    now: str = ''


_ROOT = re.compile(r"""\$json|\$node\[(["'])(.+?)\1\]\.json|\$items|\$index|\$now""")
_PART = re.compile(r"""\.([^\W\d][\w$-]*)|\[(\d+)\]|\[(["'])(.*?)\3\]""")
_TEMPLATE = re.compile(r'\{\{\s*(\$[^{}]*?)\s*\}\}')
_MISSING = object()


def parse_json(value: Any) -> Any:
    """Text that holds a JSON object or list, as that value. Anything else is returned unchanged."""
    if isinstance(value, str) and value.lstrip()[:1] in ('{', '['):
        try:
            return clean(json.loads(value))
        except (ValueError, RecursionError):
            pass
    return value


def clean(value: Any) -> Any:
    """Replace what JSON or PostgreSQL cannot store: NaN, infinities and null characters."""
    if isinstance(value, str):
        return value.replace('\0', '')
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, dict):
        return {clean(k): clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def to_text(value: Any) -> str:
    if value is None:
        return ''
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def resolve(expression: str, scope: Scope, default: Any = _MISSING) -> Any:
    """Read a path such as `$json.customer.name`. Nothing is evaluated as code."""
    root = _ROOT.match(expression)
    if not root:
        raise WorkflowError(f'Biểu thức không hợp lệ: {{{{ {expression} }}}}')
    if (label := root[2]) is not None:
        if label not in scope.nodes:
            if default is not _MISSING:
                return default
            raise WorkflowError(f'Bước “{label}” chưa chạy hoặc không tồn tại.')
        # The item at the same place when that step passed on as many, otherwise its first.
        outputs = scope.nodes[label]
        value = outputs[scope.index if len(outputs) == len(scope.items) else 0] if outputs else None
    else:
        value = {'$json': scope.item, '$items': scope.items, '$index': scope.index, '$now': scope.now}[root[0]]

    position = root.end()
    while position < len(expression):
        part = _PART.match(expression, position)
        if not part:
            raise WorkflowError(f'Biểu thức không hợp lệ: {{{{ {expression} }}}}')
        position = part.end()
        value = parse_json(value)
        key = part[1] if part[1] is not None else part[2] if part[2] is not None else part[4]
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and part[2] is not None and int(key) < len(value):
            value = value[int(key)]
        elif default is not _MISSING:
            return default
        else:
            raise WorkflowError(f'Không có trường “{key}” trong {{{{ {expression} }}}}.')
    return value


def render(template: str | None, scope: Scope, form: Callable[[Any, int], str] | None = None, default=_MISSING) -> str:
    return _TEMPLATE.sub(
        lambda match: (form or (lambda value, _: to_text(value)))(resolve(match[1], scope, default), match.start()),
        template or '',
    )


def render_value(template: str | None, scope: Scope) -> Any:
    """Like `render`, but a template that is one expression keeps the type of its value."""
    whole = _TEMPLATE.fullmatch((template or '').strip())
    return resolve(whole[1], scope) if whole else render(template, scope)


def render_url(template: str | None, scope: Scope) -> str:
    """Values inside the address are escaped. One it starts with is an address itself and stays as it is."""
    from urllib.parse import quote

    return render(
        (template or '').strip(),
        scope,
        lambda value, start: quote(to_text(value), safe='') if start else to_text(value),
    )


def render_json(template: str | None, scope: Scope) -> str:
    """Text is escaped for the quotes the author wrote around it. Other values are written as JSON."""

    def form(value, _):
        text = json.dumps(value, ensure_ascii=False)
        return text[1:-1] if isinstance(value, str) else text

    return render(template, scope, form)


# Tool arguments


def _types_of(schema: Any) -> set[str]:
    """The JSON types a property allows. Empty when its schema does not say."""
    if not isinstance(schema, dict):
        return set()
    if isinstance(allowed := schema.get('type'), (str, list)):
        return {allowed} if isinstance(allowed, str) else set(allowed)
    choices = [_types_of(choice) for choice in schema.get('anyOf') or schema.get('oneOf') or []]
    return set().union(*choices) if all(choices) else set()


def fit_arguments(arguments: dict, schema: dict) -> dict:
    """Give arguments the types a tool asks for: what is typed into a form is text. Empty optional ones are not sent."""
    properties, required = schema.get('properties') or {}, schema.get('required') or []
    fitted = {}
    for name, value in arguments.items():
        types = _types_of(properties.get(name))
        if value is None or value == '':
            if name not in required:
                continue
            if value is None or types and 'string' not in types:
                raise Refused(f'Điền tham số bắt buộc “{name}”.')
        if types and 'string' not in types and isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        elif types and types <= {'string', 'null'} and not isinstance(value, str):
            value = to_text(value)
        fitted[name] = value
    if missing := [name for name in required if name not in fitted]:
        raise Refused(f'Điền tham số bắt buộc “{missing[0]}”.')
    try:
        # The schema comes from another server. An empty registry keeps it from making this one fetch anything.
        Draft202012Validator.check_schema(schema)
        problem = next(Draft202012Validator(schema, registry=Registry()).iter_errors(fitted), None)
    except (SchemaError, Unresolvable, re.error):
        problem = None  # The tool's own server checks them.
    if problem:
        where = '.'.join(str(part) for part in problem.absolute_path)
        raise Refused(f'Tham số {f"“{where}” " if where else ""}không hợp lệ: {problem.message[:300]}')
    return fitted


# Conditions


def _number(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        raise WorkflowError(f'Phép so sánh cần một số, nhận được “{text[:200]}”.') from None


OPERATORS: dict[str, Callable[[str, str], bool]] = {
    'contains': lambda a, b: b.casefold() in a.casefold(),
    'not_contains': lambda a, b: b.casefold() not in a.casefold(),
    'starts': lambda a, b: a.casefold().startswith(b.casefold()),
    'ends': lambda a, b: a.casefold().endswith(b.casefold()),
    'equals': lambda a, b: a == b,
    'not_equals': lambda a, b: a != b,
    'gt': lambda a, b: _number(a) > _number(b),
    'gte': lambda a, b: _number(a) >= _number(b),
    'lt': lambda a, b: _number(a) < _number(b),
    'lte': lambda a, b: _number(a) <= _number(b),
    'empty': lambda a, _: not a,
    'not_empty': lambda a, _: bool(a),
}


def holds(condition: dict, scope: Scope) -> bool:
    op = condition.get('op') or 'contains'
    if op not in OPERATORS:
        raise WorkflowError(f'Phép so sánh không được hỗ trợ: {op}')
    # Asking whether a field is empty is also how to ask whether it is there.
    left = render(condition.get('left'), scope, default=None if op in ('empty', 'not_empty') else _MISSING)
    right = render(condition.get('right'), scope) if op not in ('empty', 'not_empty') else ''
    return OPERATORS[op](left.strip(), right.strip())


def conditions_hold(data: dict, scope: Scope) -> bool:
    conditions = data.get('conditions') or [{}]
    results = (holds(condition, scope) for condition in conditions)
    return any(results) if data.get('combine') == 'or' else all(results)


# Graph


def ports_of(data: dict) -> list[str]:
    kind = data['kind']
    if kind in ('output', 'stop', 'note'):
        return []
    ports = {
        'if': ['true', 'false'],
        'loop': ['done', 'loop'],
        'switch': [f'r{i}' for i in range(len(data.get('rules') or []))] + ['else'],
    }.get(kind, ['main'])
    return ports + (['error'] if data.get('onError') == 'branch' else [])


@dataclass
class Edge:
    source: str
    port: str
    target: str


class Graph:
    """The steps reachable from the trigger, checked, in an order where each follows its sources."""

    def __init__(self, workflow: dict):
        nodes, edges = workflow.get('nodes'), workflow.get('edges')
        if not isinstance(nodes, list) or not isinstance(edges, list):
            raise WorkflowError('Luồng không hợp lệ.')
        if len(nodes) > MAX_NODES or len(edges) > MAX_EDGES:
            raise WorkflowError(f'Luồng vượt giới hạn {MAX_NODES} bước hoặc {MAX_EDGES} đường nối.')
        self.nodes: dict[str, dict] = {}
        for node in nodes:
            data = node.get('data') if isinstance(node, dict) else None
            if not isinstance(data, dict) or not isinstance(node.get('id'), str) or not isinstance(data.get('label'), str):
                raise WorkflowError('Luồng có bước không hợp lệ.')
            if data.get('kind') not in KINDS:
                raise WorkflowError(f'Loại bước không được hỗ trợ: {data.get("kind")}')
            if node['id'] in self.nodes:
                raise WorkflowError('Trùng mã bước.')
            if data['kind'] != 'note':
                self.nodes[node['id']] = data
        self.input = self._only('input')
        self.output = self._only('output')

        out: dict[str, list[Edge]] = defaultdict(list)
        for edge in edges:
            edge = Edge(edge.get('source'), edge.get('sourceHandle') or 'main', edge.get('target'))
            if edge.source not in self.nodes or edge.target not in self.nodes:
                raise WorkflowError('Đường nối trỏ tới bước không tồn tại.')
            if edge.target == self.input:
                raise WorkflowError('Bước kích hoạt phải đứng đầu luồng.')
            # A port that a setting took away, such as a deleted rule, leaves its edge behind.
            if edge.port in ports_of(self.nodes[edge.source]):
                out[edge.source].append(edge)
        reachable = self._reach([self.input], out)
        self.nodes = {id: data for id, data in self.nodes.items() if id in reachable}
        self.out = {id: out[id] for id in self.nodes}

        # A loop's body is what its `loop` port leads to, up to the loop itself.
        self.bodies: dict[str, set[str]] = {}
        for id, data in self.nodes.items():
            if data['kind'] == 'loop':
                starts = [edge.target for edge in self.out[id] if edge.port == 'loop' and edge.target != id]
                self.bodies[id] = self._reach(starts, self.out, stop=id)
        self._check_loops()
        self.order = self._sort()

    def _only(self, kind: str) -> str:
        found = [id for id, data in self.nodes.items() if data['kind'] == kind]
        if len(found) != 1:
            raise WorkflowError('Cần đúng một bước kích hoạt và một bước kết quả.')
        return found[0]

    @staticmethod
    def _reach(starts: list[str], out: dict[str, list[Edge]], stop: str | None = None) -> set[str]:
        seen, queue = set(starts), list(starts)
        while queue:
            for edge in out.get(queue.pop(), []):
                if edge.target != stop and edge.target not in seen:
                    seen.add(edge.target)
                    queue.append(edge.target)
        return seen

    def is_back(self, edge: Edge) -> bool:
        return edge.target in self.bodies and (
            edge.source in self.bodies[edge.target] or (edge.source == edge.target and edge.port == 'loop')
        )

    def _check_loops(self):
        edges = [edge for edges in self.out.values() for edge in edges]
        for loop, body in self.bodies.items():
            name = self.nodes[loop]['label']
            if self.output in body:
                raise WorkflowError(f'Nối bước kết quả vào cổng Xong của “{name}”, không đặt trong vòng lặp.')
            if body and not any(edge.target == loop and edge.source in body for edge in edges):
                raise WorkflowError(f'Nối bước cuối trong vòng lặp quay lại “{name}”.')
            for edge in edges:
                inside = edge.source in body or (edge.source == loop and edge.port == 'loop')
                if edge.target in body and not inside:
                    label = self.nodes[edge.target]['label']
                    raise WorkflowError(f'Bước “{label}” trong vòng lặp “{name}” nhận dữ liệu từ bên ngoài vòng lặp.')

    def _sort(self) -> list[str]:
        forward = {id: [edge.target for edge in edges if not self.is_back(edge)] for id, edges in self.out.items()}
        waiting = dict.fromkeys(self.nodes, 0)
        for targets in forward.values():
            for target in targets:
                waiting[target] += 1
        order = [id for id, count in waiting.items() if not count]
        for id in order:
            for target in forward[id]:
                waiting[target] -= 1
                if not waiting[target]:
                    order.append(target)
        if len(order) != len(self.nodes):
            raise WorkflowError('Phát hiện vòng lặp. Dùng node Lặp để chạy lại một nhóm bước.')
        return order

    def leading_to(self, id: str) -> set[str]:
        """The step and every step it depends on."""
        if id not in self.nodes:
            raise WorkflowError('Bước này chưa được nối với bước kích hoạt.')
        back = defaultdict(list)
        for edges in self.out.values():
            for edge in edges:
                if not self.is_back(edge):
                    back[edge.target].append(Edge(edge.target, '', edge.source))
        return self._reach([id], back)


def check(workflow: dict) -> Graph:
    """Raise WorkflowError when the workflow cannot run."""
    graph = Graph(workflow)
    names = [data['label'] for data in graph.nodes.values()]
    if duplicate := next((name for name in names if names.count(name) > 1), None):
        raise WorkflowError(f'Hai bước cùng tên “{duplicate}”. Đổi tên để biểu thức trỏ đúng bước.')
    for data in graph.nodes.values():
        needed = {
            'ai': ('model', 'Chọn model'),
            'http': ('url', 'Nhập URL'),
            'code': ('code', 'Nhập mã'),
            'subflow': ('workflow', 'Chọn luồng con'),
            'mcp': ('tool', 'Chọn công cụ MCP'),
        }.get(data['kind'])
        if needed and not data.get('disabled') and not str(data.get(needed[0]) or '').strip():
            raise WorkflowError(f'{needed[1]} cho bước “{data["label"]}”.')
    return graph


# Execution


class Services(Protocol):
    async def complete(self, body: dict) -> dict:
        """One chat completion, as {content, tool_calls, usage}."""

    async def load_tools(self, ids: list[str]) -> dict[str, dict]:
        """{name: {spec, call}} of the tools this user may use."""

    async def http(self, request: dict, credential: str | None) -> dict:
        """{status, text} of a request."""

    async def code(self, code: str, inputs: dict, prints: list[str]) -> Any: ...

    async def subflow(self, id: str, items: list, depth: int) -> list: ...

    async def read_mail(self, query: str, limit: int, credential: str | None) -> tuple[list[dict], int]:
        """The newest messages a search finds, and how many it found."""

    def mcp(self, server: str) -> AbstractAsyncContextManager[Callable[[str, dict], Awaitable[Any]]]:
        """Calls tools of an MCP server, by name and with arguments, over one connection."""

    async def send_mail(self, mail: dict, credential: str | None) -> list[str]:
        """Send {to, subject, text, word}. Returns who it went to: the mailbox itself when `to` is empty."""


@dataclass
class Arrival:
    source: str
    items: list
    skills: list[str]


@dataclass
class Result:
    items: list
    reached: bool  # whether the result step ran

    @property
    def answer(self) -> str:
        if not self.reached:
            return 'Luồng kết thúc mà không tới bước kết quả: nhánh được chọn không nối tới đó hoặc không còn mục nào.'
        return '\n\n'.join(to_text(item) for item in self.items)


_SECRET_QUERY = re.compile(r'([?&](?:access_token|token|key|api_key|apikey|secret|password)=)[^&\s#]+', re.I)
HIDDEN = '[ẩn]'


def hide_secrets(request: dict) -> dict:
    """A request as the trace shows it. Any header may carry a key, whatever its name."""
    return {
        **request,
        'url': _SECRET_QUERY.sub(rf'\1{HIDDEN}', request['url']),
        'headers': {
            name: value if name.lower() in ('accept', 'content-type') else HIDDEN
            for name, value in request['headers'].items()
        },
    }


def clip(value: Any) -> tuple[Any, bool]:
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= MAX_TRACE_CHARS:
        return value, False
    return [text[:MAX_TRACE_CHARS] + '…'], True


def spread(value: Any) -> list:
    """What a step returned, as items: a list becomes one item for each of its values."""
    value = parse_json(value)
    return value if isinstance(value, list) else [value]


def _strip_fence(text: str) -> str:
    fenced = re.search(r'```(?:json)?\s*(.*?)```', text, re.S)
    return (fenced[1] if fenced else text).strip()


class Execution:
    def __init__(
        self,
        workflow: dict,
        services: Services,
        *,
        report: Callable[[dict], Awaitable[None]] | None = None,
        messages: list[dict] | None = None,
        until: str | None = None,
        use_pins: bool = False,
        depth: int = 0,
    ):
        if depth > MAX_DEPTH:
            raise WorkflowError(f'Các luồng gọi nhau quá {MAX_DEPTH} cấp.')
        self.graph = Graph(workflow) if until else check(workflow)
        self.services = services
        self.report = report
        self.messages = messages or []
        self.until = until
        self.use_pins = use_pins
        self.depth = depth
        self.needed = self.graph.leading_to(until) if until else set(self.graph.nodes)
        self.outputs: dict[str, list] = {}
        self.result = Result([], False)
        self.steps = 0
        self.sequence = 0
        self.now = datetime.now().astimezone().isoformat(timespec='seconds')

    async def run(self, items: list) -> Result:
        inbox = {self.graph.input: [Arrival('', items, [])]}
        try:
            await self._scope(set(self.graph.nodes), inbox)
        except _Reached:
            pass
        return self.result

    async def _scope(self, scope: set[str], inbox: dict[str, list[Arrival]]):
        # The loop step runs its own body, once for each batch.
        nested = set().union(*(self.graph.bodies.get(id, ()) for id in scope))
        for id in self.graph.order:
            if id in scope and id not in nested and id in inbox and id in self.needed:
                await self._step(id, inbox.pop(id), inbox)
                if id == self.until:
                    raise _Reached

    async def _step(self, id: str, arrivals: list[Arrival], inbox: dict[str, list[Arrival]]):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise WorkflowError(f'Đã dừng vì luồng chạy quá {MAX_STEPS} bước.')
        data = self.graph.nodes[id]
        items = [item for arrival in arrivals for item in arrival.items]
        skills = list(dict.fromkeys(skill for arrival in arrivals for skill in arrival.skills))
        if len(items) > MAX_ITEMS:
            raise WorkflowError(f'Bước “{data["label"]}” nhận quá {MAX_ITEMS} mục.')
        self.sequence += 1
        started = time.time()
        received, cut = clip(items)
        event = {
            'nodeId': id,
            'sequence': self.sequence,
            'kind': data['kind'],
            'label': data['label'],
            'status': 'running',
            'start': int(started * 1000),
            'ms': 0,
            'received': received,
        }
        await self._report(event)
        step = _Step(self, id, data, items, arrivals, skills, event)
        try:
            outputs = await step.run()
        except _Reached:
            # The step asked for is in this loop's body, so the loop stops there without a result.
            raise
        except (Exception, asyncio.CancelledError) as e:
            event['error'] = 'Đã dừng lượt chạy.' if isinstance(e, asyncio.CancelledError) else str(e) or type(e).__name__
            raise
        else:
            event['result'], clipped = clip(outputs)
            if clipped:
                event['result'] = {'main': event['result']}
            cut = cut or clipped
        finally:
            if step.details:
                shown, clipped = clip(step.details)
                event['input'] = shown[0] if len(shown) == 1 else shown
                cut = cut or clipped
            if cut:
                event['truncated'] = True
            event['end'] = int(time.time() * 1000)
            event['ms'] = event['end'] - event['start']
            event['status'] = 'error' if event.get('error') else 'success'
            await self._report(event)
        self.outputs[data['label']] = [item for port in outputs.values() for item in port]
        self._deliver(id, outputs, step.skills, inbox)

    def _deliver(self, id: str, outputs: dict[str, list], skills: list[str], inbox: dict[str, list[Arrival]]):
        for edge in self.graph.out[id]:
            # As in n8n, a step that gets no items does not run.
            if items := outputs.get(edge.port):
                inbox.setdefault(edge.target, []).append(Arrival(id, items, skills))

    async def _report(self, event: dict):
        if self.report:
            await self.report(dict(event))


class _Step:
    """One run of one step."""

    def __init__(self, execution, id, data, items, arrivals, skills, event):
        self.execution = execution
        self.services: Services = execution.services
        self.id, self.data, self.items, self.arrivals, self.event = id, data, items, arrivals, event
        # Skills wait for the next AI step, which uses them up.
        self.skills = skills
        self.details: list = []

    async def run(self) -> dict[str, list]:
        kind, data = self.data['kind'], self.data
        if data.get('disabled'):
            self.event['skipped'] = True
            ports = ports_of(data)
            return {ports[0]: self.items} if ports else {}
        if self.execution.use_pins and data.get('pin') is not None:
            self.event['pinned'] = True
            if kind == 'ai':
                self.skills = []
            return {'main': spread(data['pin'])}
        return await getattr(self, f'_{kind}')()

    def scope(self, index: int = 0) -> Scope:
        return Scope(
            item=self.items[index] if self.items else None,
            index=index,
            items=self.items,
            nodes=self.execution.outputs,
            now=self.execution.now,
        )

    async def attempt(self, action: Callable[[], Awaitable[list]]) -> list:
        retries = min(max(int(self.data.get('retries') or 0), 0), 5)
        for left in range(retries, -1, -1):
            try:
                return await action()
            except (Halted, Refused):
                raise
            except Exception:
                if not left:
                    raise
                self.event['retried'] = self.event.get('retried', 0) + 1
                await asyncio.sleep(min(max(float(self.data.get('retryWait') or 1), 0), 60))
        return []

    async def each(self, action: Callable[[Scope], Awaitable[list]]) -> dict[str, list]:
        """Run once for every item. A failing item stops the run unless the step says otherwise."""
        done, failed = [], []
        for index in range(len(self.items)):
            await self._guard(lambda: action(self.scope(index)), done, failed, self.items[index])
        return {'main': done, 'error': failed}

    async def once(self, action: Callable[[], Awaitable[list]]) -> dict[str, list]:
        done, failed = [], []
        await self._guard(action, done, failed, self.items[0] if len(self.items) == 1 else self.items)
        return {'main': done, 'error': failed}

    async def _guard(self, action, done: list, failed: list, item: Any):
        policy = self.data.get('onError')
        try:
            done.extend(await self.attempt(action))
        except Halted:
            raise
        except Exception as e:
            if policy not in ('continue', 'branch'):
                raise
            message = str(e) or type(e).__name__
            self.event.setdefault('error', message)
            (failed if policy == 'branch' else done).append({'error': message, 'input': item})

    # Steps

    async def _input(self):
        return {'main': self.items}

    async def _output(self):
        template = (self.data.get('value') or '').strip()
        items = [render_value(template, self.scope(i)) for i in range(len(self.items))] if template else self.items
        self.execution.result = Result(items, True)
        return {'main': items}

    async def _skill(self):
        skill = self.data.get('skill')
        if not skill:
            raise WorkflowError('Thiếu mã kỹ năng.')
        self.skills = list(dict.fromkeys([*self.skills, skill]))
        return {'main': self.items}

    async def _set(self):
        async def edit(scope: Scope) -> list:
            fields = self.data.get('fields')
            if fields:
                item = parse_json(scope.item)
                kept = dict(item) if self.data.get('keep') and isinstance(item, dict) else {}
                return [{**kept, **{f['name']: render_value(f.get('value'), scope) for f in fields if f.get('name')}}]
            template = (self.data.get('value') or '').strip()
            if template[:1] in ('{', '[') and not template.startswith('{{'):
                try:
                    return spread(json.loads(render_json(template, scope)))
                except ValueError:
                    pass
            return [parse_json(render_value(template, scope))]

        return await self.each(edit)

    async def _if(self):
        return self._route(lambda scope: 'true' if conditions_hold(self.data, scope) else 'false')

    async def _filter(self):
        return {'main': self._route(lambda scope: 'main' if conditions_hold(self.data, scope) else '').get('main', [])}

    async def _switch(self):
        rules = self.data.get('rules') or []

        def port(scope: Scope) -> str:
            for index, rule in enumerate(rules):
                if holds({**rule, 'left': self.data.get('left')}, scope):
                    return f'r{index}'
            return 'else'

        return self._route(port)

    def _route(self, choose: Callable[[Scope], str]) -> dict[str, list]:
        ports: dict[str, list] = defaultdict(list)
        for index, item in enumerate(self.items):
            try:
                port = choose(self.scope(index))
            except WorkflowError as e:
                if self.data.get('onError') != 'branch':
                    raise
                self.event.setdefault('error', str(e))
                port, item = 'error', {'error': str(e), 'input': item}
            ports[port].append(item)
        return dict(ports)

    async def _list(self):
        operation, field_ = self.data.get('operation') or 'split', (self.data.get('field') or '').strip()

        def value(index: int, default=_MISSING):
            path = f'$json.{field_}' if field_ and not field_.startswith('[') else f'$json{field_}'
            return resolve(path, self.scope(index), default)

        indexes = range(len(self.items))
        if operation == 'split':
            found = []
            for index in indexes:
                part = parse_json(value(index))
                if not isinstance(part, list):
                    raise WorkflowError(f'“{field_ or "$json"}” không phải danh sách.')
                found += part
            return {'main': found}
        if operation == 'aggregate':
            return {'main': [{field_.split('.')[-1] or 'data': [value(i, None) for i in indexes]}]}
        if operation == 'sort':

            def order(index: int):
                found = value(index, None)
                number = isinstance(found, (int, float)) and not isinstance(found, bool)
                return (found is None, not number, found if number else 0, to_text(found).casefold())

            ranked = sorted(indexes, key=order, reverse=bool(self.data.get('descending')))
            return {'main': [self.items[i] for i in ranked]}
        if operation == 'limit':
            count = max(int(self.data.get('count') or 1), 1)
            return {'main': self.items[-count:] if self.data.get('last') else self.items[:count]}
        if operation == 'unique':
            seen: dict[str, Any] = {}
            for index in indexes:
                seen.setdefault(json.dumps(value(index, None), sort_keys=True, default=str), self.items[index])
            return {'main': list(seen.values())}
        raise WorkflowError(f'Thao tác không được hỗ trợ: {operation}')

    async def _merge(self):
        mode = self.data.get('mode') or 'append'
        if mode == 'append':
            return {'main': self.items}
        sources = [[parse_json(item) for item in arrival.items] for arrival in self.arrivals]
        if any(not isinstance(item, dict) for source in sources for item in source):
            raise WorkflowError('Chỉ ghép được các mục dạng đối tượng JSON. Dùng Edit Fields để tạo trường trước.')
        if mode == 'position':
            size = max(len(source) for source in sources)
            rows = [[source[i] for source in sources if i < len(source)] for i in range(size)]
            return {'main': [{k: v for item in row for k, v in item.items()} for row in rows]}
        if mode == 'key':
            key = (self.data.get('field') or '').strip()
            if not key:
                raise WorkflowError('Nhập trường dùng để ghép.')
            merged = sources[0]
            for source in sources[1:]:
                matches: dict[str, list[dict]] = defaultdict(list)
                for item in source:
                    if key in item:
                        matches[to_text(item[key])].append(item)
                merged = [{**a, **b} for a in merged if key in a for b in matches[to_text(a[key])]]
                if len(merged) > MAX_ITEMS:
                    raise WorkflowError(f'Kết quả ghép vượt {MAX_ITEMS} mục.')
            return {'main': merged}
        raise WorkflowError(f'Kiểu ghép không được hỗ trợ: {mode}')

    async def _loop(self):
        execution, graph = self.execution, self.execution.graph
        body = graph.bodies[self.id]
        if not body:
            return {'done': self.items}
        size = max(int(self.data.get('size') or 1), 1)
        done: list = []
        for start in range(0, len(self.items), size):
            inbox: dict[str, list[Arrival]] = {}
            batch = self.items[start : start + size]
            self.event['iteration'] = start // size + 1
            execution._deliver(self.id, {'loop': batch}, self.skills, inbox)
            execution.outputs[self.data['label']] = batch
            await execution._scope(body, inbox)
            done += [item for arrival in inbox.pop(self.id, []) for item in arrival.items]
        return {'done': done}

    async def _wait(self):
        text = render(str(self.data.get('seconds') or '1'), self.scope())
        seconds = _number(text)
        if not 0 <= seconds <= 3600:
            raise WorkflowError('Thời gian chờ phải từ 0 đến 3600 giây.')
        await asyncio.sleep(seconds)
        return {'main': self.items}

    async def _stop(self):
        raise Halted(render(self.data.get('value'), self.scope()) or 'Luồng dừng tại bước này.')

    async def _http(self):
        async def call(scope: Scope) -> list:
            request = {
                'method': self.data.get('method') or 'GET',
                'url': render_url(self.data.get('url'), scope),
                'headers': {k: render(v, scope) for k, v in (self.data.get('headers') or {}).items()},
                'body': None,
            }
            if HIDDEN in json.dumps([self.data.get('url'), self.data.get('headers')], ensure_ascii=False):
                raise WorkflowError('Nhập lại khóa của bước này. Khóa đã được ẩn khi lưu lượt chạy hoặc tải JSON.')
            if request['method'] != 'GET' and (self.data.get('body') or '').strip():
                request['body'] = render_json(self.data['body'], scope)
                try:
                    json.loads(request['body'])
                except ValueError:
                    raise WorkflowError(
                        'Body không phải JSON hợp lệ. Đặt biểu thức dạng chữ trong dấu ngoặc kép.'
                    ) from None
                if not any(name.lower() == 'content-type' for name in request['headers']):
                    request['headers']['Content-Type'] = 'application/json'
            self.details.append(hide_secrets(request))
            reply = await self.services.http(request, self.data.get('credential') or None)
            self.event['httpStatus'] = reply['status']
            if not 200 <= reply['status'] < 300:
                raise WorkflowError(f'HTTP {reply["status"]}: {reply["text"][:500]}'.rstrip(': '))
            return spread(clean(reply['text']))

        return await self.each(call)

    async def _code(self):
        prints: list[str] = []

        async def execute() -> list:
            prints.clear()
            items = [parse_json(item) for item in self.items]
            inputs = {'items': items, 'item': items[0] if items else None, 'now': self.execution.now}
            value = await self.services.code(self.data.get('code') or '', inputs, prints)
            if value is None:
                raise WorkflowError('Mã chưa trả về gì. Viết giá trị cần trả ở dòng cuối cùng.')
            value = clean(value)
            return value if isinstance(value, list) else [value]

        try:
            return await self.once(execute)
        finally:
            if prints:
                self.event['logs'] = ''.join(prints)[:20_000]

    async def _subflow(self):
        async def call() -> list:
            return await self.services.subflow(self.data.get('workflow') or '', self.items, self.execution.depth + 1)

        return await self.once(call)

    async def _mail(self):
        async def read(scope: Scope) -> list:
            hours = _number(render(str(self.data.get('hours') or '24'), scope).strip())
            if not 0 < hours <= 24 * 366:
                raise WorkflowError('Khoảng thời gian đọc mail phải từ 1 giờ đến 366 ngày.')
            limit = min(max(int(self.data.get('count') or 50), 1), MAX_MAILS)
            wanted = render(self.data.get('query'), scope).strip()
            query = f'{f"({wanted}) " if wanted else ""}after:{int(time.time() - hours * 3600)} -in:drafts'
            self.details.append({'query': query, 'limit': limit})
            mails, found = await self.services.read_mail(query, limit, self.data.get('credential') or None)
            mails = clean(mails)
            return [{'found': found, 'count': len(mails), 'mails': mails}] if self.data.get('together') else mails

        return await self.each(read)

    async def _sendmail(self):
        async def send(scope: Scope) -> list:
            to = [part.strip() for part in re.split(r'[,;\n]', render(self.data.get('to'), scope)) if part.strip()]
            if wrong := next((part for part in to if not ADDRESS.fullmatch(part)), None):
                raise WorkflowError(f'Địa chỉ người nhận không hợp lệ: {wrong[:200]}')
            if len(to) > MAX_RECIPIENTS:
                raise WorkflowError(f'Mỗi email gửi tới tối đa {MAX_RECIPIENTS} người.')
            subject = ' '.join(render(self.data.get('subject'), scope).split())[:300]
            text = clean(render(self.data.get('value'), scope)).strip()
            if not subject or not text:
                raise WorkflowError('Email cần có tiêu đề và nội dung.')
            mail = {'to': to, 'subject': subject, 'text': text, 'word': bool(self.data.get('word'))}
            self.details.append(mail)
            sent_to = await self.services.send_mail(mail, self.data.get('credential') or None)
            return [{'to': sent_to, 'subject': subject, 'sent_at': datetime.now().astimezone().isoformat(timespec='seconds')}]

        return await self.each(send)

    async def _mcp(self):
        if not (tool := self.data.get('tool')):
            raise Refused('Chọn công cụ MCP.')

        def argument(template: str, scope: Scope) -> Any:
            template = template.strip()
            if template[:1] in ('{', '[') and not template.startswith('{{'):
                return parse_json(render_json(template, scope))
            return render_value(template, scope)

        async with self.services.mcp(self.data.get('server') or '') as use:

            async def call(scope: Scope) -> list:
                templates = self.data.get('arguments') or {}
                arguments = {name: argument(str(template), scope) for name, template in templates.items()}
                self.details.append({'tool': tool, 'arguments': arguments})
                return spread(clean(await use(tool, arguments)))

            return await self.each(call)

    async def _ai(self):
        data, skills = self.data, self.skills
        tools = await self.services.load_tools(data['tools']) if data.get('tools') else {}
        self.skills = []

        async def ask(scope: Scope) -> list:
            system = '\n'.join(filter(None, [render(data.get('prompt'), scope), data.get('instruction')]))
            messages = [
                *([{'role': 'system', 'content': system}] if system else []),
                *self.execution.messages,
                {'role': 'user', 'content': to_text(scope.item)},
            ]
            body = {'model': data['model'], **({'skill_ids': skills} if skills else {})}
            self.details.append({**body, 'messages': list(messages)})
            for _ in range(MAX_TOOL_ROUNDS):
                reply = await self.services.complete(
                    {
                        **body,
                        'messages': messages,
                        **({'tools': [{'type': 'function', 'function': t['spec']} for t in tools.values()]} if tools else {}),
                    }
                )
                self._count(reply.get('usage'))
                calls = reply.get('tool_calls') or []
                if not calls:
                    break
                messages = [
                    *messages,
                    {'role': 'assistant', 'content': reply.get('content') or '', 'tool_calls': calls},
                    *[await self._call_tool(tools, call) for call in calls],
                ]
            else:
                raise WorkflowError(f'Model gọi công cụ quá {MAX_TOOL_ROUNDS} vòng.')
            content = clean(reply.get('content') or '')
            if not content.strip():
                raise WorkflowError('Model không trả về nội dung.')
            if data.get('json'):
                try:
                    return spread(clean(json.loads(_strip_fence(content))))
                except ValueError:
                    raise WorkflowError(f'Model chưa trả về JSON hợp lệ: {content[:300]}') from None
            return [content]

        return await self.each(ask)

    async def _call_tool(self, tools: dict[str, dict], call: dict) -> dict:
        function = call.get('function') or {}
        name = function.get('name') or ''
        try:
            arguments = json.loads(function.get('arguments') or '{}')
            if name not in tools:
                raise ValueError(f'Tool "{name}" is not available.')
            output = to_text(await tools[name]['call'](arguments))
        except Exception as e:
            # The model reads the failure and may correct its call.
            arguments, output = function.get('arguments'), f'Error: {e}'
        shown, _ = clip(output[:20_000])
        self.event.setdefault('calls', []).append({'name': name, 'arguments': arguments, 'output': shown})
        return {'role': 'tool', 'tool_call_id': call.get('id'), 'content': output}

    def _count(self, usage: dict | None):
        total = (usage or {}).get('total_tokens')
        if isinstance(total, int):
            self.event['tokens'] = self.event.get('tokens', 0) + total
