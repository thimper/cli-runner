"""Bridge between synchronous CLIRunner callbacks and async SSE generators."""

from __future__ import annotations

import asyncio
import queue
import time
from collections.abc import AsyncIterator
from typing import Any

from cli_runner import (
    CLIConfig,
    CLIRunner,
    ClaudeAdapter,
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

_SENTINEL = object()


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
        q.put(("error", exc))
    finally:
        q.put(_SENTINEL)


async def stream_chat_completion(
    config: CLIConfig,
    request_id: str,
    model_id: str,
) -> AsyncIterator[dict]:
    """Async generator yielding SSE event dicts for sse-starlette.

    Spawns CLIRunner in a background thread and bridges events through a
    ``queue.Queue``.
    """
    q: queue.Queue = queue.Queue()
    is_first = True
    loop = asyncio.get_running_loop()

    def callback(event_type: EventType, event: Any) -> None:  # noqa: ANN401
        if event_type == EventType.TEXT and isinstance(event, TextEvent):
            q.put(("text", event.text))
        elif event_type == EventType.INIT and isinstance(event, InitEvent):
            q.put(("init", event.session_id))

    adapter = ClaudeAdapter()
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
                # Session id captured; could be stored for reuse
                pass

            elif kind == "error":
                # Forward error as a chunk with empty content
                break

        # Final chunk with finish_reason
        final_chunk = ChatCompletionChunk(
            id=f"chatcmpl-{request_id}",
            created=int(time.time()),
            model=model_id,
            choices=[
                ChunkChoice(
                    delta=DeltaContent(),
                    finish_reason="stop",
                )
            ],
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
) -> ChatCompletionResponse:
    """Non-streaming: run CLIRunner and return a complete response."""
    q: queue.Queue = queue.Queue()
    loop = asyncio.get_running_loop()
    session_id: str | None = None

    def callback(event_type: EventType, event: Any) -> None:  # noqa: ANN401
        if event_type == EventType.INIT and isinstance(event, InitEvent):
            q.put(("init", event.session_id))

    adapter = ClaudeAdapter()
    runner = CLIRunner(adapter=adapter, callback=callback)

    done: DoneEvent = await loop.run_in_executor(None, runner.run, config)

    # Drain any init events
    while not q.empty():
        kind, payload = q.get_nowait()
        if kind == "init":
            session_id = payload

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
    )
