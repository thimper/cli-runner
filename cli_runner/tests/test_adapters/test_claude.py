"""Tests for ClaudeAdapter — command building and event parsing."""
import json

import pytest

from cli_runner.adapters.claude import ClaudeAdapter
from cli_runner.types import CLIConfig, EventType


@pytest.fixture
def adapter():
    return ClaudeAdapter()


class TestBuildCommand:
    def test_basic_command(self, adapter):
        config = CLIConfig(prompt="hello world", cwd="/tmp")
        cmd = adapter.build_command(config)
        assert cmd[0] == "claude"
        assert "-p" in cmd
        assert "--output-format" in cmd
        assert "stream-json" in cmd
        # The prompt travels over stdin, never argv: argv entries are size
        # capped (128KiB each on Linux) and prompts are not.
        assert "hello world" not in cmd
        assert adapter.get_stdin_data(config) == "hello world"

    def test_blanket_skip_is_the_default(self, adapter):
        cmd = adapter.build_command(CLIConfig(prompt="hi", cwd="/tmp"))
        assert "--dangerously-skip-permissions" in cmd
        assert "--allowedTools" not in cmd

    def test_allowed_tools_replaces_blanket_skip(self, adapter):
        config = CLIConfig(prompt="hi", cwd="/tmp", allowed_tools="Read,Edit,Bash")
        cmd = adapter.build_command(config)
        idx = cmd.index("--allowedTools")
        assert cmd[idx + 1] == "Read,Edit,Bash"
        # Keeping the skip would silently widen the whitelist to everything.
        assert "--dangerously-skip-permissions" not in cmd

    def test_continue_session(self, adapter):
        cmd = adapter.build_command(
            CLIConfig(prompt="hi", cwd="/tmp", continue_session=True)
        )
        assert "--continue" in cmd
        assert "--resume" not in cmd

    def test_session_id_wins_over_continue(self, adapter):
        config = CLIConfig(
            prompt="hi", cwd="/tmp", session_id="s-1", continue_session=True
        )
        cmd = adapter.build_command(config)
        idx = cmd.index("--resume")
        assert cmd[idx + 1] == "s-1"
        assert "--continue" not in cmd

    def test_with_model(self, adapter):
        config = CLIConfig(prompt="hi", cwd="/tmp", model="opus")
        cmd = adapter.build_command(config)
        idx = cmd.index("--model")
        assert cmd[idx + 1] == "opus"

    def test_with_session_id(self, adapter):
        config = CLIConfig(prompt="hi", cwd="/tmp", session_id="sess-123")
        cmd = adapter.build_command(config)
        idx = cmd.index("--resume")
        assert cmd[idx + 1] == "sess-123"

    def test_with_extra_args(self, adapter):
        config = CLIConfig(prompt="hi", cwd="/tmp", extra_args=["--allowedTools", "Edit,Write"])
        cmd = adapter.build_command(config)
        assert "--allowedTools" in cmd
        assert "Edit,Write" in cmd


class TestParseLineInit:
    def test_init_event(self, adapter):
        line = json.dumps({"type": "system", "subtype": "init", "session_id": "s-abc"})
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.INIT
        assert event.session_id == "s-abc"

    def test_non_init_system_event(self, adapter):
        line = json.dumps({"type": "system", "subtype": "other"})
        events = list(adapter.parse_line(line))
        assert len(events) == 0


class TestParseLineAssistant:
    def test_text_block(self, adapter):
        line = json.dumps({
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "Hello world"}
                ]
            }
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.TEXT
        assert event.text == "Hello world"
        assert event.is_delta is True

    def test_tool_use_block(self, adapter):
        line = json.dumps({
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "tool-1",
                        "name": "Edit",
                        "input": {"file_path": "/foo.py", "old_string": "a", "new_string": "b"}
                    }
                ]
            }
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.TOOL_USE
        assert event.tool_id == "tool-1"
        assert event.tool_name == "Edit"
        assert event.path == "/foo.py"
        assert event.parameters["old_string"] == "a"

    def test_mixed_content(self, adapter):
        line = json.dumps({
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "Editing file..."},
                    {"type": "tool_use", "id": "t2", "name": "Write",
                     "input": {"file_path": "/new.py", "content": "print('hi')"}},
                ]
            }
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 2
        assert events[0][0] == EventType.TEXT
        assert events[1][0] == EventType.TOOL_USE

    def test_empty_text_skipped(self, adapter):
        line = json.dumps({
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": ""}]}
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 0

    def test_bash_tool_path(self, adapter):
        line = json.dumps({
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "t3", "name": "Bash",
                     "input": {"command": "ls -la"}}
                ]
            }
        })
        events = list(adapter.parse_line(line))
        assert events[0][1].path == "ls -la"

    def test_grep_tool_path(self, adapter):
        line = json.dumps({
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "t4", "name": "Grep",
                     "input": {"pattern": "TODO"}}
                ]
            }
        })
        events = list(adapter.parse_line(line))
        assert events[0][1].path == "TODO"


class TestParseLineResult:
    def test_result_event(self, adapter):
        line = json.dumps({"type": "result", "result": "Final answer here"})
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.RESULT
        assert event.text == "Final answer here"


class TestParseLineUser:
    def test_user_line_yields_tool_result(self, adapter):
        line = json.dumps({"type": "user", "message": {"content": [{"type": "tool_result"}]}})
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        assert events[0][0] == EventType.TOOL_RESULT


class TestParseLineInvalid:
    def test_invalid_json(self, adapter):
        events = list(adapter.parse_line("not json at all"))
        assert len(events) == 0

    def test_unknown_type(self, adapter):
        line = json.dumps({"type": "unknown_event"})
        events = list(adapter.parse_line(line))
        assert len(events) == 0


class TestParseLargeLine:
    def test_large_user_line_skipped(self, adapter):
        # Large user lines should yield nothing
        data = '{"type":"user",' + '"data":"' + "x" * 100_000 + '"}'
        events = list(adapter.parse_large_line(data))
        assert len(events) == 0

    def test_large_assistant_text_extracted(self, adapter):
        # Build a large assistant line with text blocks in the head
        head = '{"type":"assistant","message":{"content":[{"type":"text","text":"Hello from Claude"}'
        # Pad with filler to make it large
        filler = ',"x":"' + "y" * 100_000 + '"'
        tail = ']}}'
        line = head + filler + tail

        events = list(adapter.parse_large_line(line))
        text_events = [(t, e) for t, e in events if t == EventType.TEXT]
        assert len(text_events) >= 1
        assert text_events[0][1].text == "Hello from Claude"

    def test_large_assistant_tool_use_extracted(self, adapter):
        # Build a large assistant line where tool_use metadata appears in the TAIL
        # (the huge content is in a preceding text block, and tool_use is at the end)
        head = '{"type":"assistant","message":{"content":['
        big_text_block = '{"type":"text","text":"' + "z" * 100_000 + '"},'
        tool_block = '{"type":"tool_use","id":"BIG_TOOL","name":"Write","input":{"file_path":"/big.py","content":"short"}}'
        tail = ']}}'
        line = head + big_text_block + tool_block + tail

        events = list(adapter.parse_large_line(line))
        tool_events = [(t, e) for t, e in events if t == EventType.TOOL_USE]
        assert len(tool_events) >= 1
        assert tool_events[0][1].tool_id == "BIG_TOOL"
        assert tool_events[0][1].tool_name == "Write"
        assert tool_events[0][1].path == "/big.py"

    def test_large_unknown_type_falls_back(self, adapter):
        # Non-assistant/user large lines fall back to parse_line
        line = json.dumps({"type": "result", "result": "ok"})
        events = list(adapter.parse_large_line(line))
        assert len(events) == 1
        assert events[0][0] == EventType.RESULT

    def test_escaped_text_in_large_line(self, adapter):
        # Text with JSON escapes (newlines, quotes) should be decoded
        head = '{"type":"assistant","message":{"content":[{"type":"text","text":"line1\\nline2"}'
        filler = ',"x":"' + "y" * 100_000 + '"'
        tail = ']}}'
        line = head + filler + tail

        events = list(adapter.parse_large_line(line))
        text_events = [e for t, e in events if t == EventType.TEXT]
        assert len(text_events) >= 1
        assert "line1\nline2" == text_events[0].text
