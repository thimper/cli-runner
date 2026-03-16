"""GeminiAdapter — command building and stream-json parsing for Gemini CLI."""
from __future__ import annotations

import json
from typing import Iterator

from ..types import (
    CLIConfig,
    CLIEvent,
    ErrorEvent,
    EventType,
    InitEvent,
    ResultEvent,
    TextEvent,
    ToolResultEvent,
    ToolUseEvent,
)


class GeminiAdapter:
    """Adapter for the Gemini CLI (stream-json output with cumulative text detection)."""

    name = "Gemini"

    def __init__(self) -> None:
        # Track accumulated text length for cumulative-to-delta conversion
        self._accumulated_len: int = 0
        self._accumulated_text: str = ""

    def build_command(self, config: CLIConfig) -> list[str]:
        cmd = ["gemini", "--prompt", config.prompt, "--output-format", "stream-json", "--yolo"]
        if config.session_id:
            cmd.extend(["--resume", config.session_id])
        if config.model:
            cmd.extend(["-m", config.model])
        cmd.extend(config.extra_args)
        return cmd

    def parse_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return

        etype = event.get("type", "")

        # Init event
        if etype == "init":
            yield EventType.INIT, InitEvent(
                session_id=event.get("session_id", ""),
                raw=event,
            )
            return

        # Message (assistant text — may be cumulative or delta)
        if etype == "message":
            role = event.get("role")
            if role == "assistant":
                content = event.get("content", "")
                if not isinstance(content, str):
                    content = str(content) if content is not None else ""
                is_delta = bool(event.get("delta"))
                append_text = content
                if content and not is_delta:
                    # Detect cumulative text: if content starts with what we've accumulated,
                    # extract only the new portion
                    if content.startswith(self._accumulated_text):
                        append_text = content[len(self._accumulated_text):]
                    elif self._accumulated_text.startswith(content):
                        append_text = ""
                if append_text:
                    self._accumulated_text += append_text
                    yield EventType.TEXT, TextEvent(text=append_text, is_delta=True)
            return

        # Tool use
        if etype == "tool_use":
            params = event.get("parameters", {})
            path = (
                params.get("file_path")
                or params.get("command")
                or params.get("pattern")
                or params.get("dir_path")
                or ""
            )
            yield EventType.TOOL_USE, ToolUseEvent(
                tool_id=event.get("tool_id", ""),
                tool_name=event.get("tool_name", "tool"),
                parameters=params,
                path=path,
            )
            return

        # Tool result
        if etype == "tool_result":
            yield EventType.TOOL_RESULT, ToolResultEvent(raw=event)
            return

        # Result
        if etype == "result":
            yield EventType.RESULT, ResultEvent(
                text=event.get("text", ""),
                raw=event,
            )
            return

        # Error
        if etype == "error":
            error_msg = event.get("message") or event.get("error") or str(event)
            yield EventType.ERROR, ErrorEvent(
                message=error_msg,
                raw=event,
            )

    def parse_large_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        """Gemini has no special large-line optimization — fall back to parse_line."""
        yield from self.parse_line(line)
