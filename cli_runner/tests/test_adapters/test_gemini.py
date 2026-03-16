"""Tests for GeminiAdapter — command building and stream-json event parsing."""
import json

import pytest

from cli_runner.adapters.gemini import GeminiAdapter
from cli_runner.types import CLIConfig, EventType


@pytest.fixture
def adapter():
    return GeminiAdapter()


class TestBuildCommand:
    def test_basic_command(self, adapter):
        config = CLIConfig(prompt="explain this", cwd="/tmp")
        cmd = adapter.build_command(config)
        assert cmd[0] == "gemini"
        assert "--prompt" in cmd
        assert "explain this" in cmd
        assert "--output-format" in cmd
        assert "stream-json" in cmd
        assert "--yolo" in cmd

    def test_with_model(self, adapter):
        config = CLIConfig(prompt="hi", cwd="/tmp", model="gemini-2.5-pro")
        cmd = adapter.build_command(config)
        idx = cmd.index("-m")
        assert cmd[idx + 1] == "gemini-2.5-pro"

    def test_with_session_id(self, adapter):
        config = CLIConfig(prompt="continue", cwd="/tmp", session_id="gem-sess")
        cmd = adapter.build_command(config)
        idx = cmd.index("--resume")
        assert cmd[idx + 1] == "gem-sess"

    def test_without_session_id(self, adapter):
        config = CLIConfig(prompt="new", cwd="/tmp")
        cmd = adapter.build_command(config)
        assert "--resume" not in cmd


class TestParseLineInit:
    def test_init_event(self, adapter):
        line = json.dumps({"type": "init", "session_id": "g-123"})
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.INIT
        assert event.session_id == "g-123"


class TestParseLineMessage:
    def test_delta_text(self, adapter):
        line = json.dumps({
            "type": "message", "role": "assistant",
            "content": "Hello", "delta": True,
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        assert events[0][0] == EventType.TEXT
        assert events[0][1].text == "Hello"

    def test_cumulative_text_detection(self, adapter):
        """When content is cumulative (no delta flag), only new text should be yielded."""
        # First message: "Hello"
        line1 = json.dumps({
            "type": "message", "role": "assistant", "content": "Hello",
        })
        events1 = list(adapter.parse_line(line1))
        assert len(events1) == 1
        assert events1[0][1].text == "Hello"

        # Second message: "Hello World" (cumulative)
        line2 = json.dumps({
            "type": "message", "role": "assistant", "content": "Hello World",
        })
        events2 = list(adapter.parse_line(line2))
        assert len(events2) == 1
        assert events2[0][1].text == " World"

    def test_duplicate_cumulative_no_event(self, adapter):
        """If cumulative content is same or shorter, yield nothing."""
        line1 = json.dumps({"type": "message", "role": "assistant", "content": "Full text"})
        list(adapter.parse_line(line1))

        # Same text again
        line2 = json.dumps({"type": "message", "role": "assistant", "content": "Full"})
        events2 = list(adapter.parse_line(line2))
        assert len(events2) == 0

    def test_non_assistant_message_ignored(self, adapter):
        line = json.dumps({"type": "message", "role": "user", "content": "hi"})
        events = list(adapter.parse_line(line))
        assert len(events) == 0

    def test_non_string_content(self, adapter):
        line = json.dumps({"type": "message", "role": "assistant", "content": 42})
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        assert events[0][1].text == "42"


class TestParseLineToolUse:
    def test_tool_use_event(self, adapter):
        line = json.dumps({
            "type": "tool_use",
            "tool_id": "gt-1",
            "tool_name": "Edit",
            "parameters": {"file_path": "/foo.py", "old_string": "a", "new_string": "b"},
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.TOOL_USE
        assert event.tool_id == "gt-1"
        assert event.tool_name == "Edit"
        assert event.path == "/foo.py"

    def test_bash_tool(self, adapter):
        line = json.dumps({
            "type": "tool_use",
            "tool_id": "gt-2",
            "tool_name": "Bash",
            "parameters": {"command": "echo hello"},
        })
        events = list(adapter.parse_line(line))
        assert events[0][1].path == "echo hello"


class TestParseLineToolResult:
    def test_tool_result(self, adapter):
        line = json.dumps({"type": "tool_result", "tool_id": "gt-1"})
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        assert events[0][0] == EventType.TOOL_RESULT


class TestParseLineResult:
    def test_result_event(self, adapter):
        line = json.dumps({"type": "result", "text": "done", "stats": {"total_tokens": 500}})
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        assert events[0][0] == EventType.RESULT


class TestParseLineError:
    def test_error_event(self, adapter):
        line = json.dumps({"type": "error", "message": "rate limit exceeded"})
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.ERROR
        assert event.message == "rate limit exceeded"

    def test_error_with_error_field(self, adapter):
        line = json.dumps({"type": "error", "error": "bad request"})
        events = list(adapter.parse_line(line))
        assert events[0][1].message == "bad request"


class TestParseLineInvalid:
    def test_invalid_json(self, adapter):
        events = list(adapter.parse_line("garbage"))
        assert len(events) == 0

    def test_unknown_type(self, adapter):
        line = json.dumps({"type": "weird"})
        events = list(adapter.parse_line(line))
        assert len(events) == 0


class TestParseLargeLine:
    def test_falls_back_to_parse_line(self, adapter):
        line = json.dumps({"type": "init", "session_id": "g-big"})
        events = list(adapter.parse_large_line(line))
        assert len(events) == 1
        assert events[0][0] == EventType.INIT
