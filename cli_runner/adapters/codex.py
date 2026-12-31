"""CodexAdapter — command building and JSONL parsing for Codex CLI."""
from __future__ import annotations

import json
from typing import Iterator

from ..types import (
    CLIConfig,
    CLIEvent,
    EventType,
    InitEvent,
    TextEvent,
    ToolUseEvent,
)


class CodexAdapter:
    """Adapter for the Codex CLI (JSONL output with cumulative text)."""

    name = "Codex"

    def __init__(self) -> None:
        # Track per-item accumulated text length for delta extraction
        self._item_text_lengths: dict[str, int] = {}

    def build_command(self, config: CLIConfig) -> list[str]:
        cmd = ["codex", "exec"]
        if config.model:
            cmd.extend(["-m", config.model])
        cmd.extend(config.extra_args)
        if config.text_only:
            cmd.extend(["--ignore-user-config", "--ignore-rules", "--ephemeral", "--strict-config",
                        "--sandbox", "read-only", "-c", "project_doc_max_bytes=0",
                        "-c", 'web_search="disabled"', "-c", "tools.update_plan={enabled=false}",
                        "-c", "tools.experimental_request_user_input={enabled=false}"])
            for feature in ("shell_tool", "apps", "plugins", "multi_agent", "multi_agent_v2",
                            "view_image", "image_generation", "browser_use", "computer_use",
                            "hooks", "memories", "skill_search", "workspace_dependencies",
                            "sleep_tool", "goals", "apply_patch_freeform"):
                cmd.extend(["--disable", feature])
            cmd.extend(["--enable", "skip_host_skill_discovery"])
        else:
            cmd.append("--dangerously-bypass-approvals-and-sandbox")
        cmd.extend(["--skip-git-repo-check", "--json"])
        if config.session_id:
            cmd.extend(["resume", config.session_id])
        cmd.append(config.prompt)
        return cmd

    def parse_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return

        etype = event.get("type", "")

        # Init: thread.started → thread_id
        if etype == "thread.started":
            yield EventType.INIT, InitEvent(
                session_id=event.get("thread_id", ""),
                raw=event,
            )
            return

        # Item events
        if etype in ("item.started", "item.updated", "item.completed"):
            item = event.get("item", {})
            itype = item.get("type")
            item_id = item.get("id", "")

            # Agent message text (cumulative — compute delta)
            if itype == "agent_message":
                text = item.get("text", "")
                if text and item_id:
                    new_text = ""
                    if etype == "item.completed":
                        prev_len = self._item_text_lengths.pop(item_id, 0)
                        new_text = text[prev_len:]
                    elif etype == "item.updated":
                        prev_len = self._item_text_lengths.get(item_id, 0)
                        new_text = text[prev_len:]
                        self._item_text_lengths[item_id] = len(text)
                    if new_text:
                        yield EventType.TEXT, TextEvent(text=new_text, is_delta=True)

            # Command execution
            elif itype == "command_execution":
                cmd_str = item.get("command", "")
                if etype == "item.started":
                    yield EventType.TOOL_USE, ToolUseEvent(
                        tool_id=item_id,
                        tool_name="bash",
                        parameters={"command": cmd_str},
                        path=cmd_str[:100],
                    )
                elif etype == "item.completed":
                    from ..types import ToolResultEvent
                    yield EventType.TOOL_RESULT, ToolResultEvent(
                        tool_id=item_id,
                        raw=event,
                    )

            # File changes
            elif itype == "file_change" and etype == "item.completed":
                changes = item.get("changes", [])
                if isinstance(changes, list):
                    for ch in changes:
                        if not isinstance(ch, dict):
                            continue
                        kind = str(ch.get("kind", "")).lower()
                        path = (
                            ch.get("path")
                            or ch.get("new_path")
                            or ch.get("to")
                            or ""
                        )
                        tool_name = {
                            "add": "write", "create": "write", "write": "write", "new": "write",
                            "update": "edit", "modify": "edit", "edit": "edit", "change": "edit",
                            "delete": "delete", "remove": "delete",
                            "rename": "move", "move": "move",
                        }.get(kind, kind or "file")

                        yield EventType.TOOL_USE, ToolUseEvent(
                            tool_id=f"file_change_{item_id}_{path}",
                            tool_name=tool_name,
                            parameters=ch,
                            path=path[:100],
                        )

    def parse_large_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        """Codex has no special large-line optimization — fall back to parse_line."""
        yield from self.parse_line(line)
