"""ClaudeAdapter — command building and stream-json parsing for Claude CLI."""
from __future__ import annotations

import json
import re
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


class ClaudeAdapter:
    """Adapter for the Claude CLI (stream-json output)."""

    name = "Claude"

    def build_command(self, config: CLIConfig) -> list[str]:
        cmd = [
            "claude",
            "-p",
            "--verbose",
            "--output-format", "stream-json",
        ]

        # A whitelist and a blanket skip are mutually exclusive: passing both
        # would make the whitelist decorative, since the skip already approves
        # everything. Callers wanting a bounded set of tools set allowed_tools;
        # everyone else keeps the previous behaviour.
        if config.text_only:
            cmd.extend(["--safe-mode", "--restricted", "--tools", "", "--disable-slash-commands",
                        "--strict-mcp-config", "--no-session-persistence", "--no-chrome"])
        elif config.allowed_tools:
            cmd.extend(["--allowedTools", config.allowed_tools])
        else:
            cmd.append("--dangerously-skip-permissions")

        if config.model:
            cmd.extend(["--model", config.model])
        if config.session_name:
            cmd.extend(["--name", config.session_name])
        cmd.extend(config.extra_args)

        # An explicit id beats "whatever ran last here".
        if config.session_id:
            cmd.extend(["--resume", config.session_id])
        elif config.continue_session:
            cmd.append("--continue")
        return cmd

    def get_stdin_data(self, config: CLIConfig) -> str | None:
        # Pass prompt via stdin to bypass Linux MAX_ARG_STRLEN (128KiB per argv entry).
        return config.prompt

    def parse_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            return

        msg_type = data.get("type")

        # Init: system.subtype=init → session_id
        if msg_type == "system" and data.get("subtype") == "init":
            yield EventType.INIT, InitEvent(
                session_id=data.get("session_id", ""),
                raw=data,
            )
            return

        # Assistant message with content blocks
        if msg_type == "assistant":
            content = data.get("message", {}).get("content", [])
            for block in content:
                block_type = block.get("type")
                if block_type == "text":
                    text = block.get("text", "")
                    if text:
                        yield EventType.TEXT, TextEvent(text=text, is_delta=True)
                elif block_type == "tool_use":
                    tool_input = block.get("input", {})
                    path = (
                        tool_input.get("file_path")
                        or tool_input.get("command")
                        or tool_input.get("pattern")
                        or ""
                    )
                    yield EventType.TOOL_USE, ToolUseEvent(
                        tool_id=block.get("id", ""),
                        tool_name=block.get("name", ""),
                        parameters=tool_input,
                        path=path,
                    )

        # User messages are tool results
        elif msg_type == "user":
            yield EventType.TOOL_RESULT, ToolResultEvent(raw=data)

        # Result event
        elif msg_type == "result":
            yield EventType.RESULT, ResultEvent(
                text=data.get("result", ""),
                raw=data,
            )

    def parse_large_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        """Lightweight parsing for large lines to avoid full json.loads on megabyte inputs."""
        line_len = len(line)

        # Large user events are tool results (e.g., Read output) — skip
        if '"type":"user"' in line[:200] or '"type": "user"' in line[:200]:
            return

        # Large assistant lines: extract text from head, tool_use from tail
        if '"type":"assistant"' in line[:200] or '"type": "assistant"' in line[:200]:
            # Extract text blocks from the head
            head_size = min(line_len, 10_000)
            head = line[:head_size]
            for tm in re.finditer(r'"type"\s*:\s*"text"\s*,\s*"text"\s*:\s*"', head):
                start = tm.end()
                text_chars = []
                i = start
                while i < len(head):
                    if head[i] == '\\' and i + 1 < len(head):
                        text_chars.append(head[i:i + 2])
                        i += 2
                    elif head[i] == '"':
                        break
                    else:
                        text_chars.append(head[i])
                        i += 1
                extracted = "".join(text_chars)
                try:
                    extracted = json.loads(f'"{extracted}"')
                except (json.JSONDecodeError, ValueError):
                    pass
                if extracted.strip():
                    yield EventType.TEXT, TextEvent(text=extracted, is_delta=True)

            # Scan the tail for tool_use blocks
            tail_size = min(line_len, 10_000)
            tail = line[-tail_size:]
            for m in re.finditer(r'"type"\s*:\s*"tool_use"', tail):
                region = tail[max(0, m.start() - 200):min(len(tail), m.end() + 500)]
                id_m = re.search(r'"id"\s*:\s*"([^"]+)"', region)
                name_m = re.search(r'"name"\s*:\s*"([^"]+)"', region)
                if not id_m or not name_m:
                    continue
                tool_id = id_m.group(1)
                tool_name = name_m.group(1)
                # For file tools, extract path without full parse
                tool_input: dict = {}
                if tool_name in ("Write", "Edit", "Read"):
                    fp_m = re.search(r'"file_path"\s*:\s*"([^"]*)"', tail[m.start():])
                    if fp_m:
                        tool_input["file_path"] = fp_m.group(1)[:100]
                elif tool_name == "Bash":
                    cmd_m = re.search(r'"command"\s*:\s*"([^"]*)"', tail[m.start():])
                    if cmd_m:
                        tool_input["command"] = cmd_m.group(1)[:100]
                elif tool_name in ("Glob", "Grep"):
                    pat_m = re.search(r'"pattern"\s*:\s*"([^"]*)"', tail[m.start():])
                    if pat_m:
                        tool_input["pattern"] = pat_m.group(1)[:100]

                path = (
                    tool_input.get("file_path")
                    or tool_input.get("command")
                    or tool_input.get("pattern")
                    or ""
                )
                yield EventType.TOOL_USE, ToolUseEvent(
                    tool_id=tool_id,
                    tool_name=tool_name,
                    parameters=tool_input,
                    path=path,
                )
            return

        # Fallback for other large lines
        yield from self.parse_line(line)
