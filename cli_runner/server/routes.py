"""FastAPI route handlers."""

from __future__ import annotations

import os
import tempfile
import time
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse

from cli_runner import CLIConfig

# CLI working directory: --cwd flag > CLI_RUNNER_CWD env > ~/.cli-runner
_DEFAULT_CWD = os.path.join(os.path.expanduser("~"), ".cli-runner")
os.makedirs(_DEFAULT_CWD, exist_ok=True)
_CLI_CWD = os.environ.get("CLI_RUNNER_CWD", _DEFAULT_CWD)

# Per-request image drop dir; CLI reads files via @path refs in the prompt.
_IMAGE_ROOT = os.environ.get(
    "CLI_RUNNER_IMAGE_DIR",
    os.path.join(tempfile.gettempdir(), "cli-runner-images"),
)

from .message_formatter import messages_to_prompt
from .model_registry import MODEL_REGISTRY, resolve_model
from .models import (
    ChatCompletionRequest,
    ModelList,
    ModelObject,
)
from .session import SessionManager
from .streaming import run_chat_completion, stream_chat_completion

router = APIRouter()
session_manager = SessionManager()


@router.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "provider": "cli-runner",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


@router.get("/v1/models")
async def list_models() -> ModelList:
    data = [
        ModelObject(id=m.id, owned_by=m.owned_by) for m in MODEL_REGISTRY.values()
    ]
    return ModelList(data=data)


@router.post("/v1/chat/completions")
async def chat_completions(req: ChatCompletionRequest):  # noqa: ANN201
    model_def = resolve_model(req.model)
    if model_def is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown model: {req.model}. "
            f"Available: {', '.join(MODEL_REGISTRY)}",
        )

    request_id = uuid.uuid4().hex[:24]
    image_dir = os.path.join(_IMAGE_ROOT, request_id)
    prompt = messages_to_prompt(req.messages, image_dir=image_dir)

    # Session lookup
    session_id: str | None = None
    session_name: str | None = None
    if req.user:
        entry = session_manager.get(req.user)
        if entry is not None:
            session_id = entry.session_id

    # Auto-generate session name from prompt (first request only)
    if not session_id:
        session_name = prompt.strip().split("\n")[-1][:50].strip()

    config = CLIConfig(
        prompt=prompt,
        model=model_def.cli_model,
        session_id=session_id,
        session_name=session_name,
        cwd=_CLI_CWD,
    )

    # Callback to persist CLI session_id for future requests
    def _save_session(sid: str) -> None:
        if req.user:
            session_manager.set(req.user, sid, model_def.id)

    if req.stream:
        return EventSourceResponse(
            stream_chat_completion(
                config, request_id, model_def.id, save_session=_save_session,
            ),
            media_type="text/event-stream",
        )

    response = await run_chat_completion(
        config, request_id, model_def.id, save_session=_save_session,
    )
    return response
