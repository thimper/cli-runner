"""Event types, data classes, and configuration for CLI Runner."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterator, Union


class EventType(Enum):
    INIT = "init"
    TEXT = "text"
    TOOL_USE = "tool_use"
    TOOL_RESULT = "tool_result"
    ERROR = "error"
    RESULT = "result"
    DONE = "done"
    CANCELLED = "cancelled"


@dataclass
class InitEvent:
    session_id: str
    raw: dict = field(default_factory=dict)


@dataclass
class TextEvent:
    text: str
    is_delta: bool = True


@dataclass
class ToolUseEvent:
    tool_id: str
    tool_name: str
    parameters: dict = field(default_factory=dict)
    path: str = ""


@dataclass
class ToolResultEvent:
    tool_id: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class ErrorEvent:
    message: str
    raw: dict = field(default_factory=dict)


@dataclass
class ResultEvent:
    text: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class DoneEvent:
    accumulated_text: str = ""
    session_id: str | None = None
    exit_code: int | None = None
    cancelled: bool = False
    timed_out: bool = False
    stderr_lines: list[str] = field(default_factory=list)
    file_changes: list[dict] = field(default_factory=list)


CLIEvent = Union[InitEvent, TextEvent, ToolUseEvent, ToolResultEvent, ErrorEvent, ResultEvent, DoneEvent]

EventCallback = Callable[[EventType, CLIEvent], None]


@dataclass
class CLIConfig:
    prompt: str
    cwd: str = field(default_factory=os.getcwd)
    session_id: str | None = None
    session_name: str | None = None
    model: str | None = None
    extra_args: list[str] = field(default_factory=list)
    text_only: bool = False
    env: dict[str, str] | None = None
    startup_timeout: float = 90.0
    stale_timeout: float = 300.0
    large_line_threshold: int = 50_000

    # Comma-separated tool whitelist. When set, the adapter pre-approves only
    # these tools instead of bypassing permission checks wholesale — the
    # difference between "may edit files and run commands" and "may do
    # anything". Leave None to keep the blanket-skip default.
    allowed_tools: str | None = None

    # Resume the most recent session in cwd rather than a specific id. Ignored
    # when session_id is set, since an explicit id is the stronger statement.
    continue_session: bool = False
