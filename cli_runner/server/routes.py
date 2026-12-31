"""FastAPI route handlers."""

from __future__ import annotations

import os
import json
from pathlib import Path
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
    # Advertise exact Codex models and their supported efforts from its catalog.
    # Read only catalog metadata, never Codex auth or configuration files.
    try:
        cache = json.loads((Path.home() / ".codex" / "models_cache.json").read_text())
        for model in cache.get("models", []):
            if not isinstance(model, dict):
                continue
            slug = model.get("slug")
            if not isinstance(slug, str) or not slug.startswith("gpt-"):
                continue
            efforts = [
                item["effort"] for item in model.get("supported_reasoning_levels", [])
                if isinstance(item, dict) and item.get("effort") in
                {"low", "medium", "high", "xhigh", "max", "ultra"}
            ]
            data.append(ModelObject(id=slug, display_name=model.get("display_name"),
                                    owned_by="openai", supported_reasoning_efforts=efforts))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return ModelList(data=data)


@router.post("/v1/chat/completions")
async def chat_completions(req: ChatCompletionRequest):  # noqa: ANN201
    model_def = resolve_model(req.model)
    # The adapter resolves this ID again. Preserve explicit provider prefixes
    # so custom Codex models cannot fall back to Claude or share its sessions.
    model_id = req.model if "/" in req.model else model_def.id
    if req.reasoning_effort is not None and model_def.owned_by != "openai":
        raise HTTPException(400, "reasoning_effort is supported only for Codex models")
    if req.text_only and (model_def.owned_by not in {"openai", "anthropic"} or req.user
                          or any(message.image_urls() for message in req.messages)):
        raise HTTPException(400, "text_only requires Codex/Claude, no session reuse, and no images")

    request_id = uuid.uuid4().hex[:24]
    image_dir = os.path.join(_IMAGE_ROOT, request_id)
    prompt = messages_to_prompt(req.messages, image_dir=image_dir)

    # Session lookup
    session_id: str | None = None
    session_name: str | None = None
    if req.user:
        entry = session_manager.get(req.user)
        if entry is not None and entry.model == model_id:
            session_id = entry.session_id

    # Auto-generate session name from prompt (first request only)
    if not session_id:
        session_name = prompt.strip().split("\n")[-1][:50].strip()

    workdir = tempfile.TemporaryDirectory(prefix="cli-runner-text-") if req.text_only else None
    config = CLIConfig(
        prompt=prompt,
        model=model_def.cli_model,
        session_id=session_id,
        session_name=session_name,
        cwd=workdir.name if workdir else _CLI_CWD,
        text_only=req.text_only,
        extra_args=(
            ["-c", f'model_reasoning_effort="{req.reasoning_effort}"']
            if req.reasoning_effort is not None else []
        ),
    )

    # Callback to persist CLI session_id for future requests
    def _save_session(sid: str) -> None:
        if req.user:
            session_manager.set(req.user, sid, model_id)

    if req.stream:
        async def generate():
            try:
                async for event in stream_chat_completion(
                    config, request_id, model_id, save_session=_save_session,
                ):
                    yield event
            finally:
                if workdir:
                    workdir.cleanup()

        return EventSourceResponse(
            generate(),
            media_type="text/event-stream",
        )

    try:
        response = await run_chat_completion(
            config, request_id, model_id, save_session=_save_session,
        )
    finally:
        if workdir:
            workdir.cleanup()
    return response
