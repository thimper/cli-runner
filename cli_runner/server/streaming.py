"""Bridge between synchronous CLIRunner callbacks and async SSE generators."""

from __future__ import annotations

import asyncio
import logging
import queue
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

logger = logging.getLogger("cli_runner.debug")

from fastapi import HTTPException

from cli_runner import (
    CLIConfig,
    CLIRunner,
    ClaudeAdapter,
    CodexAdapter,
    ErrorEvent,
    GeminiAdapter,
    EventType,
    TextEvent,
    InitEvent,
    DoneEvent,
)

from .models import (
    ChatCompletionChunk,
    ChatCompletionResponse,
    Choice,
    ChoiceMessage,
    ChunkChoice,
    DeltaContent,
    Usage,
)
from .model_registry import resolve_model

_SENTINEL = object()


def _get_adapter(model_id: str):  # noqa: ANN202
    mdef = resolve_model(model_id)
    if mdef.owned_by == "google":
        return GeminiAdapter()
    if mdef.owned_by == "openai":
        return CodexAdapter()
    return ClaudeAdapter()


def _run_sync(
    runner: CLIRunner,
    config: CLIConfig,
    q: queue.Queue,
) -> None:
    """Execute CLIRunner.run() in a thread, forwarding events to *q*."""
    try:
        done = runner.run(config)
        q.put(("done", done))
    except Exception as exc:
        logger.warning("RUN exception: %s", exc)
        q.put(("error", exc))
    finally:
        q.put(_SENTINEL)


async def stream_chat_completion(
    config: CLIConfig,
    request_id: str,
    model_id: str,
    *,
    save_session: Callable[[str], None] | None = None,
) -> AsyncIterator[dict]:
    """Async generator yielding SSE event dicts for sse-starlette.

    Spawns CLIRunner in a background thread and bridges events through a
    ``queue.Queue``.  When *save_session* is provided it is called with the
    CLI-returned ``session_id`` so the caller can persist it.
    """
    q: queue.Queue = queue.Queue()
    is_first = True
    succeeded = False
    session_id: str | None = None
    loop = asyncio.get_running_loop()

    def callback(event_type: EventType, event: Any) -> None:  # noqa: ANN401
        if event_type == EventType.ERROR:
            logger.warning("ERROR message=%s raw=%s", getattr(event, 'message', '?'), str(getattr(event, 'raw', {}))[:500])
            q.put(("error", getattr(event, "message", str(event))))
        elif event_type == EventType.TEXT and isinstance(event, TextEvent):
            q.put(("text", event.text))
        elif event_type == EventType.INIT and isinstance(event, InitEvent):
            q.put(("init", event.session_id))

    adapter = _get_adapter(model_id)
    runner = CLIRunner(adapter=adapter, callback=callback)

    # Launch synchronous run in a thread
    fut = loop.run_in_executor(None, _run_sync, runner, config, q)

    try:
        while True:
            # Async-wait for next queue item
            try:
                item = await asyncio.wait_for(
                    loop.run_in_executor(None, q.get, True, 1.0),
                    timeout=2.0,
                )
            except (asyncio.TimeoutError, queue.Empty):
                # Check if the background task finished unexpectedly
                if fut.done():
                    break
                continue

            if item is _SENTINEL:
                break

            kind, payload = item

            if kind == "text":
                chunk = ChatCompletionChunk(
                    id=f"chatcmpl-{request_id}",
                    created=int(time.time()),
                    model=model_id,
                    choices=[
                        ChunkChoice(
                            delta=DeltaContent(
                                role="assistant" if is_first else None,
                                content=payload,
                            ),
                            finish_reason=None,
                        )
                    ],
                )
                is_first = False
                yield {"data": chunk.model_dump_json()}

            elif kind == "init":
                session_id = payload
                if save_session and payload:
                    save_session(payload)

            elif kind == "error":
                logger.warning("STREAM error: %s", payload)
                break

            elif kind == "done":
                done_evt = payload
                succeeded = (not done_evt.cancelled and not done_evt.timed_out
                             and done_evt.exit_code == 0 and bool(done_evt.accumulated_text))
                if done_evt.accumulated_text == "" and not done_evt.cancelled:
                    logger.warning(
                        "STREAM empty response: exit=%s timed_out=%s stderr=%s",
                        done_evt.exit_code, done_evt.timed_out,
                        done_evt.stderr_lines[-3:] if done_evt.stderr_lines else [],
                    )

        # Final chunk with finish_reason
        final_chunk = ChatCompletionChunk(
            id=f"chatcmpl-{request_id}",
            created=int(time.time()),
            model=model_id,
            choices=[
                ChunkChoice(
                    delta=DeltaContent(),
                    finish_reason="stop" if succeeded else "error",
                )
            ],
            session_id=session_id,
        )
        yield {"data": final_chunk.model_dump_json()}
        yield {"data": "[DONE]"}

    except asyncio.CancelledError:
        runner.cancel()
        raise
    finally:
        # Ensure the background thread finishes
        if not fut.done():
            runner.cancel()
        await fut


async def run_chat_completion(
    config: CLIConfig,
    request_id: str,
    model_id: str,
    *,
    save_session: Callable[[str], None] | None = None,
) -> ChatCompletionResponse:
    """Non-streaming: run CLIRunner and return a complete response."""
    q: queue.Queue = queue.Queue()
    loop = asyncio.get_running_loop()
    session_id: str | None = None
    error_message: str | None = None

    def callback(event_type: EventType, event: Any) -> None:  # noqa: ANN401
        nonlocal error_message
        if event_type == EventType.INIT and isinstance(event, InitEvent):
            q.put(("init", event.session_id))
        elif event_type == EventType.ERROR and isinstance(event, ErrorEvent):
            # Keep the first error — it's usually the most informative
            if error_message is None:
                error_message = event.message

    adapter = _get_adapter(model_id)
    runner = CLIRunner(adapter=adapter, callback=callback)

    done: DoneEvent = await loop.run_in_executor(None, runner.run, config)

    # Drain any init events
    while not q.empty():
        kind, payload = q.get_nowait()
        if kind == "init":
            session_id = payload

    if save_session and session_id:
        save_session(session_id)

    # Surface spawn/runtime failures as HTTP 500 instead of returning an empty
    # 200 OK body. Without this, PATH-class bugs (e.g. systemd unit missing
    # ~/.local/bin, so `claude` isn't found) silently produce empty replies
    # that clients like WeChat render as "no response."
    spawn_failed = done.accumulated_text == "" and not done.cancelled and (
        (done.exit_code is not None and done.exit_code != 0) or done.stderr_lines
    )
    if error_message or spawn_failed:
        stderr_tail = " | ".join(done.stderr_lines[-3:]) if done.stderr_lines else ""
        detail = error_message or "CLI produced no output"
        if done.exit_code is not None:
            detail = f"{detail} (exit={done.exit_code})"
        if stderr_tail:
            detail = f"{detail} stderr: {stderr_tail}"
        logger.warning("run_chat_completion failed: %s", detail)
        raise HTTPException(status_code=500, detail=detail)

    return ChatCompletionResponse(
        id=f"chatcmpl-{request_id}",
        created=int(time.time()),
        model=model_id,
        choices=[
            Choice(
                message=ChoiceMessage(content=done.accumulated_text),
            )
        ],
        usage=Usage(),
        session_id=session_id,
    )
