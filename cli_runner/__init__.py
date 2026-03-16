"""cli_runner — A reusable library for running CLI tools with streaming output.

Usage:
    from cli_runner import CLIRunner, CLIConfig
    from cli_runner.adapters import ClaudeAdapter, CodexAdapter, GeminiAdapter

    def on_event(event_type, event):
        print(f"{event_type}: {event}")

    runner = CLIRunner(ClaudeAdapter(), callback=on_event)
    done = runner.run(CLIConfig(prompt="Hello", cwd="/tmp", model="opus"))
    print(done.accumulated_text)
"""

from .adapters import ClaudeAdapter, CodexAdapter, GeminiAdapter
from .process import SubprocessRunner
from .protocol import CLIAdapter
from .runner import CLIRunner
from .types import (
    CLIConfig,
    CLIEvent,
    DoneEvent,
    ErrorEvent,
    EventCallback,
    EventType,
    InitEvent,
    ResultEvent,
    TextEvent,
    ToolResultEvent,
    ToolUseEvent,
)
from .watchdog import Watchdog

__all__ = [
    "CLIAdapter",
    "CLIConfig",
    "CLIEvent",
    "CLIRunner",
    "ClaudeAdapter",
    "CodexAdapter",
    "DoneEvent",
    "ErrorEvent",
    "EventCallback",
    "EventType",
    "GeminiAdapter",
    "InitEvent",
    "ResultEvent",
    "SubprocessRunner",
    "TextEvent",
    "ToolResultEvent",
    "ToolUseEvent",
    "Watchdog",
]
