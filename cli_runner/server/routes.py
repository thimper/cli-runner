"""FastAPI route handlers."""

from __future__ import annotations

import time
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse

from cli_runner import CLIConfig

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

    prompt = messages_to_prompt(req.messages)
    request_id = uuid.uuid4().hex[:24]

    # Session lookup
    session_id: str | None = None
    if req.user:
        entry = session_manager.get(req.user)
        if entry is not None:
            session_id = entry.session_id

    config = CLIConfig(
        prompt=prompt,
        model=model_def.cli_model,
        session_id=session_id,
    )

    if req.stream:
        return EventSourceResponse(
            stream_chat_completion(config, request_id, model_def.id),
            media_type="text/event-stream",
        )

    response = await run_chat_completion(config, request_id, model_def.id)
    return response
