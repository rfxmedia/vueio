"""Sandboxed Code Mode execution for the Vue.io MCP server.

Runs agent-authored Python inside pydantic-monty's isolated Rust interpreter
(no filesystem, network, environment variables, or host imports). The only
capabilities bridged into the sandbox are Vue.io's canonical in-process API
actions, evaluated on every call with the caller's exact agent credential.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
from typing import Any

import anyio
from pydantic_monty import (
    AsyncFunctionSnapshot,
    AsyncMonty,
    AsyncNameLookupSnapshot,
    CollectString,
    MontyComplete,
    MontyCrashedError,
    MontyError,
    MontyRuntimeError,
    MontySyntaxError,
    ResourceLimits,
)

from app.services import agent_actions
from app.services.agent_actions import Action, ActionInputError, ActionResponse

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 60_000
MAX_INLINE_DATA_CHARS = 512
MAX_CODE_CHARS = 32_000
MAX_STDOUT_CHARS = 32_000
MAX_READ_CALLS = 100
MAX_WRITE_CALLS = 25
MAX_PARALLEL_BATCH = 10
MAX_PARALLEL_CONCURRENCY = 6
MAX_WAIT_PER_CALL = 5.0
MAX_TOTAL_WAIT_SECS = 30.0

SANDBOX_LIMITS = ResourceLimits(
    max_memory=32 * 1024 * 1024,
    max_turn_duration_secs=10.0,
    max_feed_duration_secs=120.0,
    max_recursion_depth=64,
    max_suspensions=300,
    max_total_sleep_secs=0.0,
)

FAILURE_HINTS = {
    401: 'The agent key is no longer valid. Ask the person to create a new key in Vue.io.',
    403: 'The person this agent acts for cannot do this in Vue.io. Tell them what was refused.',
    404: 'It does not exist, or this person cannot see it.',
    409: 'It changed or conflicts with current data. Read it again, then decide whether to retry.',
    413: 'Ask for less, for example with a filter or a lower limit.',
    422: 'Check the inputs with find_actions(query=..., detailed=True).',
    429: 'Too many requests. Wait a minute, then retry.',
}


def compact_value(value: Any) -> Any:
    """Replace embedded data URLs and strip hidden Unicode control characters."""
    if isinstance(value, dict):
        return {key: compact_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [compact_value(item) for item in value]
    if isinstance(value, tuple):
        return [compact_value(item) for item in value]
    if isinstance(value, str):
        if value.startswith('data:') and len(value) > MAX_INLINE_DATA_CHARS:
            media_type = value[5:].split(';', 1)[0].split(',', 1)[0] or 'binary'
            return f'[{media_type} data left out, {len(value)} characters. Fetch the image route instead, for example the comment annotated-frame.jpg.]'
        return agent_actions.clean_text(value)
    return value


def summarize_payload(value: Any, *, max_items: int = 3, max_depth: int = 2) -> Any:
    """Build a bounded structural summary when a JSON payload exceeds MAX_TEXT_CHARS."""
    if isinstance(value, dict):
        if max_depth <= 0:
            return {'_keys': list(value)[:20], '_key_count': len(value)}
        out: dict[str, Any] = {}
        for key, item in value.items():
            if isinstance(item, (str, int, float, bool)) or item is None:
                out[key] = item if not isinstance(item, str) or len(item) <= 400 else item[:400] + '…'
            elif isinstance(item, list):
                out[key] = {
                    '_count': len(item),
                    '_sample': [summarize_payload(el, max_items=2, max_depth=max_depth - 1) for el in item[:max_items]],
                }
            elif isinstance(item, dict):
                out[key] = summarize_payload(item, max_items=max_items, max_depth=max_depth - 1)
            else:
                out[key] = str(item)[:200]
        return out
    if isinstance(value, list):
        return {
            '_count': len(value),
            '_sample': [summarize_payload(el, max_items=2, max_depth=max_depth - 1) for el in value[:max_items]],
        }
    if isinstance(value, str) and len(value) > 400:
        return value[:400] + '…'
    return value


def response_detail(response: ActionResponse) -> str:
    try:
        detail = response.json().get('detail') if response.is_json else None
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, list):
        detail = '; '.join(
            f"{'.'.join(str(part) for part in item.get('loc', ())[1:]) or 'request'}: {item.get('msg')}"
            for item in detail
            if isinstance(item, dict)
        )
    if not detail:
        detail = response.body[:300].decode('utf-8', errors='replace').strip() or 'no details'
    return agent_actions.clean_text(str(detail))


def _derive_step_key(base_key: str, step: int) -> str:
    candidate = f'{base_key}:w{step}'
    if len(candidate) <= 200:
        return candidate
    digest = hashlib.sha256(base_key.encode('utf-8')).hexdigest()[:32]
    return f'cm-{digest}-w{step}'


def _parse_action_inputs(args: tuple, kwargs: dict, *, allow_key: bool = False) -> tuple[str, dict, str | None]:
    if not args or not isinstance(args[0], str) or not args[0].strip():
        raise ValueError('First argument must be the action name string, e.g. read("get_project", project_id="...").')
    action_name = args[0].strip()
    inputs: dict[str, Any] = {}
    if len(args) > 2:
        raise ValueError('Pass inputs as keyword arguments or as one dict argument.')
    if len(args) == 2:
        if args[1] is not None:
            if not isinstance(args[1], dict):
                raise ValueError('Second positional argument must be a dict of action inputs.')
            inputs.update(args[1])
    extra = dict(kwargs)
    explicit_key: str | None = None
    if allow_key:
        if 'idempotency_key' in extra:
            explicit_key = extra.pop('idempotency_key')
        if 'key' in extra and explicit_key is None:
            explicit_key = extra.pop('key')
    if 'arguments' in extra and isinstance(extra['arguments'], dict) and len(extra) == 1 and not inputs:
        inputs.update(extra.pop('arguments'))
    else:
        inputs.update(extra)
    return action_name, inputs, explicit_key


def _decode_action_response(action: Action, response: ActionResponse) -> Any:
    if response.status >= 400:
        hint = FAILURE_HINTS.get(response.status, '')
        if not action.reads and response.status >= 500:
            hint = 'A change may already have happened. Read current state before retrying with the same idempotency_key.'
        elif not action.reads and response.status == 413:
            hint = ''
        msg = f'Vue.io returned {response.status} on {action.name}: {response_detail(response)}'
        if hint:
            msg = f'{msg} ({hint})'
        raise RuntimeError(msg)
    if not response.body:
        return {'ok': True, 'status': response.status}
    if response.is_json:
        try:
            return compact_value(response.json())
        except ValueError:
            return agent_actions.clean_text(response.body.decode('utf-8', errors='replace'))
    media_type = response.content_type.split(';', 1)[0].strip().lower()
    if media_type.startswith('text/'):
        return agent_actions.clean_text(response.body.decode('utf-8', errors='replace'))
    return {
        'binary': True,
        'content_type': media_type or 'application/octet-stream',
        'bytes': len(response.body),
        'note': 'Binary/image payloads cannot be inspected inside Code Mode; use frame_get or review_frame directly for images.',
    }


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return compact_value(value) if isinstance(value, str) else value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return agent_actions.clean_text(str(value))


class CodeModeRunner:
    """Manages an isolated AsyncMonty worker pool for /api/mcp Code Mode calls."""

    def __init__(self, *, max_processes: int = 4):
        self._max_processes = max_processes
        self._pool: AsyncMonty | None = None

    @contextlib.asynccontextmanager
    async def run(self):
        pool = AsyncMonty(
            min_processes=0,
            max_processes=self._max_processes,
            execution_clock='cpu',
            request_timeout=180.0,
            max_checkouts_per_worker=500,
        )
        async with pool:
            self._pool = pool
            try:
                yield self
            finally:
                self._pool = None

    async def execute(
        self,
        code: str,
        *,
        allow_writes: bool,
        idempotency_key: str | None,
        agent: dict,
        catalog: dict[str, Action],
        aliases: dict[str, Action],
        app,
    ) -> tuple[str, bool]:
        if self._pool is None:
            return 'Code Mode sandbox is not running.', True
        if not isinstance(code, str) or not code.strip():
            return 'Provide Python code to run.', True
        if len(code) > MAX_CODE_CHARS:
            return f'Code is too long ({len(code)} chars; limit is {MAX_CODE_CHARS}).', True
        if allow_writes and not (isinstance(idempotency_key, str) and idempotency_key.strip()):
            return 'execute_write needs an idempotency_key: a new unique value, such as a UUID.', True

        from app.limiter import agent_request_allowed

        read_count = 0
        write_count = 0
        total_wait = 0.0
        script_key = idempotency_key.strip() if isinstance(idempotency_key, str) else ''

        def lookup_action(name: str) -> Action:
            action = catalog.get(name) or aliases.get(name)
            if action is None or (action.admin_only and not agent['is_admin']):
                raise ValueError(f'Unknown action {name!r}. Call find("...") to discover available actions.')
            return action

        async def run_one_read(name: str, inputs: dict) -> Any:
            nonlocal read_count
            action = lookup_action(name)
            if not action.reads:
                raise PermissionError(
                    f'{action.name} makes a change ({action.method} {action.path}); '
                    + ('use write(...)' if allow_writes else 'use execute_write')
                    + ' instead of read(...).'
                )
            read_count += 1
            if read_count > MAX_READ_CALLS:
                raise RuntimeError(f'Script exceeded the {MAX_READ_CALLS} read-call limit.')
            if not agent_request_allowed(agent['key_id']):
                raise RuntimeError('Too many agent requests. Wait a minute, then retry.')
            response = await agent_actions.run_action(
                app,
                action,
                inputs,
                agent_key=agent['key'],
                client=agent['client'],
                origin=agent['origin'],
            )
            logger.info(
                'Agent action %s (code) by %s with key %r: %s %s -> %s',
                action.name, agent['user_id'], agent['key_name'], action.method, action.path, response.status,
            )
            return _decode_action_response(action, response)

        async def run_one_write(name: str, inputs: dict, explicit_key: str | None) -> Any:
            nonlocal write_count
            if not allow_writes:
                raise PermissionError('execute_read is read-only and cannot run write actions; use execute_write.')
            action = lookup_action(name)
            if action.reads:
                raise ValueError(f'{action.name} is read-only (GET); call it with read(...) instead of write(...).')
            write_count += 1
            if write_count > MAX_WRITE_CALLS:
                raise RuntimeError(f'Script exceeded the {MAX_WRITE_CALLS} write-call limit.')
            if not agent_request_allowed(agent['key_id']):
                raise RuntimeError('Too many agent requests. Wait a minute, then retry.')
            step_key = explicit_key.strip() if isinstance(explicit_key, str) and explicit_key.strip() else _derive_step_key(script_key, write_count)
            response = await agent_actions.run_action(
                app,
                action,
                inputs,
                agent_key=agent['key'],
                client=agent['client'],
                origin=agent['origin'],
                idempotency_key=step_key,
            )
            logger.info(
                'Agent action %s (code) by %s with key %r: %s %s -> %s',
                action.name, agent['user_id'], agent['key_name'], action.method, action.path, response.status,
            )
            return _decode_action_response(action, response)

        async def handle_call(fn_name: str, args: tuple, kwargs: dict) -> Any:
            nonlocal total_wait
            if fn_name == 'find':
                query = str(args[0] if args else kwargs.get('query') or '')
                limit = max(1, min(40, int(args[1] if len(args) > 1 else kwargs.get('limit') or 10)))
                detailed = bool(args[2] if len(args) > 2 else kwargs.get('detailed', False))
                found = agent_actions.find_actions(catalog, query, is_admin=agent['is_admin'], limit=limit)
                return [
                    {
                        'action': a.name,
                        'tool': a.tool,
                        'kind': 'read' if a.reads else 'write',
                        'method': a.method,
                        'path': a.path,
                        'summary': a.summary,
                        'signature': agent_actions.format_signature(a, detailed=detailed),
                    }
                    for a in found
                ]
            if fn_name == 'describe':
                name = str(args[0] if args else kwargs.get('action') or '')
                return agent_actions.describe(lookup_action(name))
            if fn_name == 'read':
                action_name, inputs, _ = _parse_action_inputs(args, kwargs, allow_key=False)
                return await run_one_read(action_name, inputs)
            if fn_name == 'read_many':
                calls = args[0] if args else kwargs.get('calls')
                if not isinstance(calls, (list, tuple)):
                    raise ValueError('read_many expects a list of (action_name, args_dict) pairs or {"action": ..., "arguments": ...} dicts.')
                if len(calls) > MAX_PARALLEL_BATCH:
                    raise ValueError(f'read_many accepts at most {MAX_PARALLEL_BATCH} calls at once.')
                parsed: list[tuple[str, dict]] = []
                for item in calls:
                    if isinstance(item, (list, tuple)) and len(item) in (1, 2) and isinstance(item[0], str):
                        parsed.append((item[0].strip(), dict(item[1]) if len(item) == 2 and isinstance(item[1], dict) else {}))
                    elif isinstance(item, dict) and isinstance(item.get('action'), str):
                        parsed.append((item['action'].strip(), dict(item.get('arguments') or {})))
                    else:
                        raise ValueError('Each read_many entry must be (action_name, args_dict) or {"action": ..., "arguments": ...}.')
                results: list[Any] = [None] * len(parsed)
                sem = anyio.Semaphore(MAX_PARALLEL_CONCURRENCY)

                async def worker(idx: int, act: str, inp: dict):
                    async with sem:
                        results[idx] = await run_one_read(act, inp)

                async with anyio.create_task_group() as tg:
                    for idx, (act, inp) in enumerate(parsed):
                        tg.start_soon(worker, idx, act, inp)
                return results
            if fn_name == 'write':
                if not allow_writes:
                    raise PermissionError('execute_read is read-only and cannot run write actions; use execute_write.')
                action_name, inputs, explicit_key = _parse_action_inputs(args, kwargs, allow_key=True)
                return await run_one_write(action_name, inputs, explicit_key)
            if fn_name == 'wait':
                raw_secs = args[0] if args else kwargs.get('seconds', 1.0)
                seconds = float(raw_secs)
                if seconds < 0 or seconds > MAX_WAIT_PER_CALL:
                    raise ValueError(f'wait(seconds) must be between 0 and {MAX_WAIT_PER_CALL}.')
                if total_wait + seconds > MAX_TOTAL_WAIT_SECS:
                    raise RuntimeError(f'Total wait time cannot exceed {MAX_TOTAL_WAIT_SECS} seconds per script.')
                total_wait += seconds
                await anyio.sleep(seconds)
                return seconds
            raise NameError(f'name {fn_name!r} is not defined')

        stdout = CollectString()
        try:
            async with self._pool.checkout(limits=SANDBOX_LIMITS) as session:
                snap = await session.feed_start(code, print_callback=stdout)
                while not isinstance(snap, MontyComplete):
                    if isinstance(snap, AsyncFunctionSnapshot):
                        try:
                            value = await handle_call(snap.function_name, snap.args, snap.kwargs)
                            snap = await snap.resume({'return_value': value})
                        except ActionInputError as exc:
                            snap = await snap.resume({'exc_type': 'ValueError', 'message': str(exc)})
                        except PermissionError as exc:
                            snap = await snap.resume({'exc_type': 'PermissionError', 'message': str(exc)})
                        except NameError as exc:
                            snap = await snap.resume({'exc_type': 'NameError', 'message': str(exc)})
                        except (ValueError, TypeError) as exc:
                            snap = await snap.resume({'exc_type': 'ValueError', 'message': str(exc)})
                        except Exception as exc:
                            # ExceptionGroup from anyio task group (read_many): unwrap first leaf error.
                            if hasattr(exc, 'exceptions') and exc.exceptions:
                                first = exc.exceptions[0]
                                exc_type = type(first).__name__ if type(first).__name__ in {'ValueError', 'PermissionError', 'RuntimeError'} else 'RuntimeError'
                                snap = await snap.resume({'exc_type': exc_type, 'message': str(first)})
                            else:
                                snap = await snap.resume({'exc_type': 'RuntimeError', 'message': str(exc)})
                    elif isinstance(snap, AsyncNameLookupSnapshot):
                        snap = await snap.resume()
                    else:
                        return f'Unsupported sandbox suspension: {type(snap).__name__}', True
                raw_result = snap.output
        except MontySyntaxError as exc:
            return f'Python syntax error: {agent_actions.clean_text(str(exc))}', True
        except MontyRuntimeError as exc:
            return f'Script error: {agent_actions.clean_text(str(exc))}', True
        except MontyCrashedError:
            logger.warning('Monty worker crashed during MCP script by %s', agent['user_id'])
            return 'The sandbox worker stopped while running this script. Simplify the script and try again.', True
        except MontyError as exc:
            return f'Sandbox error: {agent_actions.clean_text(str(exc))}', True

        printed = agent_actions.clean_text(stdout.output or '').strip()
        if len(printed) > MAX_STDOUT_CHARS:
            printed = printed[:MAX_STDOUT_CHARS] + '\n…[stdout truncated]'

        if raw_result is None:
            if printed:
                return printed[:MAX_TEXT_CHARS], False
            return 'Done.', False

        safe = _json_safe(raw_result)
        text = json.dumps(safe, ensure_ascii=False, separators=(',', ':')) if not isinstance(safe, str) else safe
        if printed:
            combined = f'{printed}\n---\n{text}'
        else:
            combined = text
        if len(combined) > MAX_TEXT_CHARS:
            summary = json.dumps(summarize_payload(safe), ensure_ascii=False, separators=(',', ':'))
            return (
                f'Script return value exceeded {MAX_TEXT_CHARS} characters ({len(combined)} chars). '
                'Filter or project the data inside your script before returning.\n'
                f'Summary: {summary[:4000]}'
            ), True
        return combined, False
