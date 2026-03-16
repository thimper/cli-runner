"""Tests for cli_runner.types — data classes and enums."""
import pytest

from cli_runner.types import (
    CLIConfig,
    DoneEvent,
    ErrorEvent,
    EventType,
    InitEvent,
    ResultEvent,
    TextEvent,
    ToolResultEvent,
    ToolUseEvent,
)


class TestEventType:
    def test_all_values(self):
        assert EventType.INIT.value == "init"
        assert EventType.TEXT.value == "text"
        assert EventType.TOOL_USE.value == "tool_use"
        assert EventType.TOOL_RESULT.value == "tool_result"
        assert EventType.ERROR.value == "error"
        assert EventType.RESULT.value == "result"
        assert EventType.DONE.value == "done"
        assert EventType.CANCELLED.value == "cancelled"


class TestInitEvent:
    def test_defaults(self):
        e = InitEvent(session_id="abc")
        assert e.session_id == "abc"
        assert e.raw == {}

    def test_with_raw(self):
        e = InitEvent(session_id="x", raw={"type": "init"})
        assert e.raw["type"] == "init"


class TestTextEvent:
    def test_defaults(self):
        e = TextEvent(text="hello")
        assert e.text == "hello"
        assert e.is_delta is True

    def test_non_delta(self):
        e = TextEvent(text="full", is_delta=False)
        assert e.is_delta is False


class TestToolUseEvent:
    def test_defaults(self):
        e = ToolUseEvent(tool_id="t1", tool_name="Edit")
        assert e.parameters == {}
        assert e.path == ""

    def test_with_path(self):
        e = ToolUseEvent(tool_id="t1", tool_name="Read", path="/foo/bar.py")
        assert e.path == "/foo/bar.py"


class TestToolResultEvent:
    def test_defaults(self):
        e = ToolResultEvent()
        assert e.tool_id == ""
        assert e.raw == {}


class TestErrorEvent:
    def test_message(self):
        e = ErrorEvent(message="bad thing")
        assert e.message == "bad thing"


class TestResultEvent:
    def test_defaults(self):
        e = ResultEvent()
        assert e.text == ""
        assert e.raw == {}


class TestDoneEvent:
    def test_defaults(self):
        e = DoneEvent()
        assert e.accumulated_text == ""
        assert e.session_id is None
        assert e.exit_code is None
        assert e.cancelled is False
        assert e.timed_out is False
        assert e.stderr_lines == []
        assert e.file_changes == []

    def test_filled(self):
        e = DoneEvent(
            accumulated_text="result",
            session_id="s1",
            exit_code=0,
            cancelled=True,
            timed_out=True,
            stderr_lines=["err"],
            file_changes=[{"type": "edit"}],
        )
        assert e.accumulated_text == "result"
        assert e.cancelled is True
        assert e.file_changes[0]["type"] == "edit"


class TestCLIConfig:
    def test_minimal(self):
        c = CLIConfig(prompt="hello")
        assert c.prompt == "hello"
        assert c.session_id is None
        assert c.model is None
        assert c.extra_args == []
        assert c.env is None
        assert c.startup_timeout == 90.0
        assert c.stale_timeout == 300.0
        assert c.large_line_threshold == 50_000

    def test_full(self):
        c = CLIConfig(
            prompt="do stuff",
            cwd="/tmp",
            session_id="s1",
            model="opus",
            extra_args=["--flag"],
            startup_timeout=30.0,
        )
        assert c.model == "opus"
        assert c.extra_args == ["--flag"]
        assert c.startup_timeout == 30.0
