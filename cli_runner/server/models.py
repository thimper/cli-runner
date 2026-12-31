"""Pydantic request/response types (OpenAI-compatible format)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


# ── Request ──────────────────────────────────────────────────────────


class ChatMessage(BaseModel):
    role: str  # "system" | "user" | "assistant"
    content: Any = ""

    def text_content(self) -> str:
        """Extract plain text from content (string, array of parts, or other).

        Follows openclaw's approach: accept unknown content and extract text
        at runtime, supporting OpenAI content part types (text, input_text).
        """
        if isinstance(self.content, str):
            return self.content
        if isinstance(self.content, list):
            parts: list[str] = []
            for part in self.content:
                if not isinstance(part, dict):
                    continue
                ptype = part.get("type", "")
                text = part.get("text")
                input_text = part.get("input_text")
                if ptype in ("text", "input_text") and isinstance(text, str):
                    parts.append(text)
                elif isinstance(input_text, str):
                    parts.append(input_text)
            return "\n".join(parts)
        return ""

    def image_urls(self) -> list[str]:
        """Extract image URLs from OpenAI-style multimodal content parts.

        Recognizes:
          - {"type": "image_url", "image_url": {"url": "data:..."}} (OpenAI chat)
          - {"type": "image_url", "image_url": "data:..."} (shorthand)
          - {"type": "input_image", "image_url": "..."} (OpenAI Responses)
          - {"type": "image", "source": {"data": "...", "media_type": "..."}}
            or {"type": "image", "source": {"url": "..."}} (Anthropic-ish)
        """
        if not isinstance(self.content, list):
            return []
        urls: list[str] = []
        for part in self.content:
            if not isinstance(part, dict):
                continue
            ptype = part.get("type", "")
            if ptype in ("image_url", "input_image"):
                iu = part.get("image_url")
                if isinstance(iu, dict):
                    url = iu.get("url")
                    if isinstance(url, str) and url:
                        urls.append(url)
                elif isinstance(iu, str) and iu:
                    urls.append(iu)
            elif ptype == "image":
                src = part.get("source")
                if isinstance(src, dict):
                    url = src.get("url")
                    if isinstance(url, str) and url:
                        urls.append(url)
                        continue
                    data = src.get("data")
                    media = src.get("media_type") or "image/png"
                    if isinstance(data, str) and data:
                        urls.append(f"data:{media};base64,{data}")
        return urls


class ChatCompletionRequest(BaseModel):
    model: str = "codex"
    messages: list[ChatMessage]
    stream: bool = False
    reasoning_effort: Literal["low", "medium", "high", "xhigh", "max", "ultra"] | None = None
    text_only: bool = False
    temperature: float | None = None
    max_tokens: int | None = None
    top_p: float | None = None
    frequency_penalty: float | None = None
    presence_penalty: float | None = None
    user: str | None = None  # maps to session


# ── Non-streaming response ──────────────────────────────────────────


class ChoiceMessage(BaseModel):
    role: str = "assistant"
    content: str


class Choice(BaseModel):
    index: int = 0
    message: ChoiceMessage
    finish_reason: str = "stop"


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatCompletionResponse(BaseModel):
    id: str
    object: str = "chat.completion"
    created: int
    model: str
    choices: list[Choice]
    usage: Usage = Field(default_factory=Usage)
    session_id: str | None = None


# ── Streaming chunk ─────────────────────────────────────────────────


class DeltaContent(BaseModel):
    role: str | None = None
    content: str | None = None


class ChunkChoice(BaseModel):
    index: int = 0
    delta: DeltaContent
    finish_reason: str | None = None


class ChatCompletionChunk(BaseModel):
    id: str
    object: str = "chat.completion.chunk"
    created: int
    model: str
    choices: list[ChunkChoice]
    session_id: str | None = None


# ── Models list ─────────────────────────────────────────────────────


class ModelObject(BaseModel):
    id: str
    display_name: str | None = None
    supported_reasoning_efforts: list[str] = Field(default_factory=list)
    object: str = "model"
    created: int = 0
    owned_by: str = "anthropic"


class ModelList(BaseModel):
    object: str = "list"
    data: list[ModelObject]
