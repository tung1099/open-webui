"""Log finished chat turns to LangSmith. Does nothing unless LANGSMITH_API_KEY is set.

The SDK reads LANGSMITH_ENDPOINT, LANGSMITH_WORKSPACE_ID, LANGSMITH_HIDE_INPUTS and
LANGSMITH_HIDE_OUTPUTS itself.
"""

import asyncio
import datetime as dt
import logging
import threading
import time

from open_webui.env import ENABLE_LANGSMITH, LANGSMITH_API_KEY, LANGSMITH_PROJECT
from open_webui.utils.chat_id import is_temporary_chat_id

log = logging.getLogger(__name__)

_client = None
_client_lock = threading.Lock()


def _text(content) -> str:
    """Text only: images and files stay here, a placeholder marks where they were."""
    if isinstance(content, list):
        return '\n'.join(
            part.get('text') or '' if part.get('type') == 'text' else f'[{part.get("type")}]' for part in content
        )
    return content or ''


def _send(turn: dict, user_id: str | None, started_at: float, ended_at: float) -> None:
    global _client
    from langsmith import Client
    from langsmith.run_trees import RunTree

    with _client_lock:
        if _client is None:
            _client = Client(api_key=LANGSMITH_API_KEY)

    *history, answer = [{'role': m.get('role'), 'content': _text(m.get('content'))} for m in turn['messages']]
    metadata = {
        'ls_provider': 'viettel-ai',
        'ls_model_name': turn.get('model'),
        'user_id': user_id,
        **({'thread_id': turn['chat_id']} if turn.get('chat_id') else {}),
    }
    usage = turn['messages'][-1].get('usage') or {}
    tokens = {key: usage[key] for key in ('input_tokens', 'output_tokens', 'total_tokens') if key in usage}
    if tokens:
        # In metadata rather than outputs, so token counts survive LANGSMITH_HIDE_OUTPUTS.
        metadata['usage_metadata'] = tokens

    # post() only queues the run; the client sends it from its own thread.
    RunTree(
        client=_client,
        project_name=LANGSMITH_PROJECT,
        name='open-webui-chat',
        run_type='llm',
        inputs={'messages': history},
        outputs={'messages': [answer]},
        start_time=dt.datetime.fromtimestamp(started_at, dt.UTC),
        end_time=dt.datetime.fromtimestamp(ended_at, dt.UTC),
        extra={'metadata': metadata},
    ).post()


async def log_chat_turn(turn: dict, metadata: dict) -> None:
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
    try:
        await asyncio.to_thread(_send, turn, metadata.get('user_id'), metadata.get('started_at') or ended_at, ended_at)
    except Exception:
        log.exception('Could not log the chat turn to LangSmith')


async def flush() -> None:
    """Give queued runs a moment to leave before shutdown."""
    if _client is not None:
        await asyncio.to_thread(_client.flush, timeout=3)
