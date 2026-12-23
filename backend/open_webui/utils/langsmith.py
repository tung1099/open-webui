"""Log finished chat turns to LangSmith. Does nothing unless LANGSMITH_API_KEY is set.

A turn is one trace. Its child runs are the steps behind the answer: model calls, tool calls,
web search and document lookup. Steps are collected while the turn runs and sent when it ends.

The SDK reads LANGSMITH_ENDPOINT, LANGSMITH_WORKSPACE_ID, LANGSMITH_HIDE_INPUTS and
LANGSMITH_HIDE_OUTPUTS itself.
"""

import asyncio
import datetime as dt
import functools
import json
import logging
import re
import threading
import time
from contextvars import ContextVar

from open_webui.constants import TASKS
from open_webui.env import ENABLE_LANGSMITH, LANGSMITH_API_KEY, LANGSMITH_PROJECT
from open_webui.utils.chat_id import is_temporary_chat_id
from open_webui.utils.response import normalize_usage
from starlette.responses import Response, StreamingResponse

log = logging.getLogger(__name__)

# Longer texts are cut: a tool can return megabytes, and every later model call repeats them.
MAX_TEXT_LENGTH = 100_000
DATA_URI = re.compile(r'data:[\w.+-]+/[\w.+-]+;base64,[A-Za-z0-9+/=]+')
BARE_BASE64 = re.compile(r'[A-Za-z0-9+/_-]{1000,}={0,2}')
# Model calls that run beside the answer and are no part of it.
SIDE_TASKS = {TASKS.TITLE_GENERATION, TASKS.FOLLOW_UP_GENERATION, TASKS.TAGS_GENERATION, TASKS.EMOJI_GENERATION}

_client = None
_client_lock = threading.Lock()
# Steps of the turn running in this context; None when nothing is recorded.
_steps: ContextVar[list | None] = ContextVar('langsmith_steps', default=None)


####################################
# Collecting steps
####################################


def trace_turn(handler):
    """Give each call of `handler` its own list of steps."""

    @functools.wraps(handler)
    async def wrapper(*args, **kwargs):
        token = _steps.set([] if ENABLE_LANGSMITH else None)
        try:
            return await handler(*args, **kwargs)
        finally:
            _steps.reset(token)

    return wrapper


def current_steps() -> list | None:
    return _steps.get()


async def _record_stream(stream, step):
    try:
        async for chunk in stream:
            step['chunks'].append(chunk)
            step['ended_at'] = time.time()
            yield chunk
    finally:
        if hasattr(stream, 'aclose'):
            await stream.aclose()


async def trace_model_call(form_data: dict, call):
    """Await `call`, the model request made with `form_data`, and record it."""
    steps = _steps.get()
    task = (form_data.get('metadata') or {}).get('task')
    if steps is None or task in SIDE_TASKS:
        return await call

    step = {
        'type': 'llm',
        'name': str(task or form_data.get('model')),
        'model': form_data.get('model'),
        # Copied now, because the request may still be changed on its way out.
        'messages': [dict(message) for message in form_data.get('messages') or []],
        'started_at': time.time(),
    }
    steps.append(step)
    try:
        response = await call
    except Exception as e:
        step.update(error=str(e), ended_at=time.time())
        raise
    step['ended_at'] = time.time()
    if isinstance(response, StreamingResponse):
        step['chunks'] = []
        response.body_iterator = _record_stream(response.body_iterator, step)
    else:
        step['response'] = response
    return response


def trace_tool_call(handler):
    """Record each tool `execute_tool_call` runs. A call that waits for approval is not a step yet."""

    @functools.wraps(handler)
    async def wrapper(form_data, metadata, event_caller, tool_call, history=None):
        started_at = time.time()
        result = await handler(form_data, metadata, event_caller, tool_call, history)
        steps = _steps.get()
        if steps is not None:
            params, output, _, _ = result
            failed = tool_call.get('status') == 'failed'
            steps.append(
                {
                    'type': 'tool',
                    'name': tool_call.get('name') or 'tool',
                    # A call that failed before running has no parsed parameters.
                    'inputs': params or ({'arguments': tool_call.get('arguments')} if failed else {}),
                    'output': output,
                    'failed': failed,
                    'started_at': tool_call.get('started_at') or started_at,
                    'ended_at': tool_call.get('ended_at') or time.time(),
                }
            )
        return result

    return wrapper


def trace_retrieval(name: str, find_documents):
    """Record a lookup that runs before the model. `find_documents` reads its result; None means it did not run."""

    def decorator(handler):
        @functools.wraps(handler)
        async def wrapper(request, form_data, *args, **kwargs):
            started_at = time.time()
            result = await handler(request, form_data, *args, **kwargs)
            steps = _steps.get()
            documents = find_documents(result) if steps is not None else None
            if documents is not None:
                question = next(
                    (m.get('content') for m in reversed(form_data.get('messages') or []) if m.get('role') == 'user'), ''
                )
                steps.append(
                    {
                        'type': 'retriever',
                        'name': name,
                        'inputs': {'query': _text(question)},
                        'output': documents,
                        'started_at': started_at,
                        'ended_at': time.time(),
                    }
                )
            return result

        return wrapper

    return decorator


####################################
# Turning them into runs (in a worker thread)
####################################


def _clean(text: str) -> str:
    text = '[file]' if BARE_BASE64.fullmatch(text) else DATA_URI.sub('[file]', text)
    if len(text) > MAX_TEXT_LENGTH:
        return f'{text[:MAX_TEXT_LENGTH]}\n[{len(text) - MAX_TEXT_LENGTH} more characters]'
    return text


def _text(content) -> str:
    """Text only: images and files stay here, a placeholder marks where they were."""
    if isinstance(content, list):
        content = '\n'.join(
            part.get('text') or '' if 'text' in part else f'[{part.get("type")}]'
            for part in content
            if isinstance(part, dict)
        )
    return _clean(content) if isinstance(content, str) else ''


def _value(value):
    """`value` as plain JSON, with every text in it cleaned."""
    if isinstance(value, dict):
        return {str(key): _value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_value(item) for item in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, (bytes, Response)):
        return f'[{type(value).__name__}]'
    return _clean(str(value))


def _message(message: dict) -> dict:
    return {
        'role': message.get('role'),
        'content': _text(message.get('content')),
        **{key: _value(message[key]) for key in ('tool_calls', 'tool_call_id', 'name') if message.get(key)},
    }


def _read_output_items(items: list) -> dict:
    """The answer in a Responses API output list."""
    answer = {'role': 'assistant', 'content': ''}
    for item in items:
        if item.get('type') == 'message':
            answer['content'] += _text(item.get('content'))
        elif item.get('type') == 'function_call':
            function = {'name': item.get('name'), 'arguments': item.get('arguments')}
            answer.setdefault('tool_calls', []).append(
                {'id': item.get('call_id'), 'type': 'function', 'function': function}
            )
    return answer


def _read_stream(chunks: list) -> tuple[dict, dict, object]:
    """The answer, token usage and error in the chunks of a streamed model response."""
    text = ''
    for chunk in chunks:
        chunk = chunk.decode('utf-8', 'replace') if isinstance(chunk, bytes) else chunk
        # Some sources yield whole lines without their line break, others yield raw pieces of the stream.
        text += '\n' + chunk if chunk.startswith('data:') else chunk

    content, reasoning, calls, usage, error = [], [], {}, {}, None
    for line in text.splitlines():
        try:
            event = json.loads(line.removeprefix('data:'))
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get('error'):
            error = _value(event['error'])
        if isinstance(event.get('response'), dict) and event['response'].get('output'):
            return _read_output_items(event['response']['output']), event['response'].get('usage') or {}, error
        usage = event.get('usage') or usage
        for choice in event.get('choices') or []:
            delta = choice.get('delta') or {}
            content.append(delta.get('content') or '')
            reasoning.append(delta.get('reasoning_content') or delta.get('reasoning') or '')
            for part in delta.get('tool_calls') or []:
                call = calls.setdefault(
                    part.get('index', len(calls)),
                    {'id': None, 'type': 'function', 'function': {'name': '', 'arguments': ''}},
                )
                call['id'] = call['id'] or part.get('id')
                for key, value in (part.get('function') or {}).items():
                    if key in call['function'] and isinstance(value, str):
                        call['function'][key] += value

    answer = {'role': 'assistant', 'content': _text(''.join(content))}
    if any(reasoning):
        answer['reasoning_content'] = _text(''.join(reasoning))
    if calls:
        answer['tool_calls'] = list(calls.values())
    return answer, usage, error


def _read_answer(step: dict) -> tuple[dict, dict, object]:
    if step.get('error'):
        return {}, {}, step['error']
    if 'chunks' in step:
        return _read_stream(list(step['chunks']))

    response = step.get('response')
    if isinstance(response, Response):
        return {}, {}, _clean(bytes(response.body).decode('utf-8', 'replace'))
    if not isinstance(response, dict):
        return {}, {}, None
    if response.get('output'):
        return _read_output_items(response['output']), response.get('usage') or {}, None
    message = next((choice.get('message') for choice in response.get('choices') or []), None) or {}
    answer = {**_message(message), 'role': 'assistant'}
    return answer, response.get('usage') or {}, _value(response['error']) if response.get('error') else None


def _time(timestamp: float) -> dt.datetime:
    return dt.datetime.fromtimestamp(timestamp, dt.UTC)


def _model_metadata(model: str, usage: dict) -> dict:
    usage = normalize_usage(usage)
    tokens = {key: usage[key] for key in ('input_tokens', 'output_tokens', 'total_tokens') if key in usage}
    return {
        'ls_provider': 'viettel-ai',
        'ls_model_name': model,
        # In metadata rather than outputs, so token counts survive LANGSMITH_HIDE_OUTPUTS.
        **({'usage_metadata': tokens} if tokens else {}),
    }


def _post_step(root, step: dict) -> None:
    metadata, error = {}, None
    if step['type'] == 'llm':
        answer, usage, error = _read_answer(step)
        inputs = {'messages': [_message(message) for message in step['messages']]}
        outputs = {'messages': [answer]} if answer else {}
        metadata = _model_metadata(step['model'], usage)
    elif step['type'] == 'retriever':
        inputs, outputs = step['inputs'], {'documents': _value(step['output'])}
    else:
        # Tool servers return (data, headers); headers can hold credentials.
        result = step['output'][0] if isinstance(step['output'], tuple) and step['output'] else step['output']
        inputs, outputs = _value(step['inputs']), {'output': _value(result)}

    failed = bool(error) or step.get('failed')
    if error:
        outputs['error'] = error
    root.create_child(
        name=step['name'],
        run_type=step['type'],
        inputs=inputs,
        outputs=outputs,
        # The detail is in outputs, which LANGSMITH_HIDE_OUTPUTS covers; this field is always sent.
        error='Failed' if failed else None,
        start_time=_time(step['started_at']),
        end_time=_time(step['ended_at']),
        extra={'metadata': metadata},
    ).post()


def _send(turn: dict, user_id: str | None, steps: list, started_at: float, ended_at: float) -> None:
    global _client
    from langsmith import Client
    from langsmith.run_trees import RunTree

    with _client_lock:
        if _client is None:
            _client = Client(api_key=LANGSMITH_API_KEY)

    *history, answer = [{'role': m.get('role'), 'content': _text(m.get('content'))} for m in turn['messages']]
    metadata = {
        'user_id': user_id,
        # Child runs inherit it, which LangSmith needs to count their tokens in the thread.
        **({'thread_id': turn['chat_id']} if turn.get('chat_id') else {}),
    }
    # LangSmith adds up the tokens of the model calls. Without any (an agent, say) the turn carries its own.
    has_model_calls = any(step['type'] == 'llm' for step in steps)
    if not has_model_calls:
        metadata |= _model_metadata(turn.get('model'), turn['messages'][-1].get('usage') or {})

    # post() only queues the run; the client sends it from its own thread.
    root = RunTree(
        client=_client,
        project_name=LANGSMITH_PROJECT,
        name='open-webui-chat',
        run_type='chain' if has_model_calls else 'llm',
        inputs={'messages': history},
        outputs={'messages': [answer]},
        start_time=_time(started_at),
        end_time=_time(ended_at),
        extra={'metadata': metadata},
    )
    root.post()
    for step in sorted(steps, key=lambda step: step['started_at']):
        try:
            _post_step(root, step)
        except Exception:
            log.exception('Could not log a step of the chat turn to LangSmith')


async def log_chat_turn(turn: dict, metadata: dict, steps: list | None = None) -> None:
    """Queue one answer. `turn` is an outlet filter body; a logging problem never reaches the chat."""
    messages = turn.get('messages') or []
    if (
        not ENABLE_LANGSMITH
        or not messages
        or messages[-1].get('role') != 'assistant'
        or is_temporary_chat_id(turn.get('chat_id'))
    ):
        return

    ended_at = time.time()
    finished = [step for step in steps or [] if step.get('ended_at')]
    try:
        await asyncio.to_thread(
            _send, turn, metadata.get('user_id'), finished, metadata.get('started_at') or ended_at, ended_at
        )
    except Exception:
        log.exception('Could not log the chat turn to LangSmith')


async def flush() -> None:
    """Give queued runs a moment to leave before shutdown."""
    if _client is not None:
        await asyncio.to_thread(_client.flush, timeout=3)
