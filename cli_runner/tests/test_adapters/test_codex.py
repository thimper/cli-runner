"""Tests for CodexAdapter — command building and JSONL event parsing."""
import json

import pytest

from cli_runner.adapters.codex import CodexAdapter
from cli_runner.types import CLIConfig, EventType


@pytest.fixture
def adapter():
    return CodexAdapter()


class TestBuildCommand:
    def test_basic_command(self, adapter):
        config = CLIConfig(prompt="fix the bug", cwd="/tmp")
        cmd = adapter.build_command(config)
        assert cmd[0] == "codex"
        assert "exec" in cmd
        assert "--json" in cmd
        assert "--dangerously-bypass-approvals-and-sandbox" in cmd
        assert "--skip-git-repo-check" in cmd
        assert cmd[-1] == "fix the bug"

    def test_with_model(self, adapter):
        config = CLIConfig(prompt="hi", cwd="/tmp", model="current-model")
        cmd = adapter.build_command(config)
        idx = cmd.index("-m")
        assert cmd[idx + 1] == "current-model"

    def test_with_session_id(self, adapter):
        config = CLIConfig(prompt="continue", cwd="/tmp", session_id="thread-abc")
        cmd = adapter.build_command(config)
        assert "resume" in cmd
        idx = cmd.index("resume")
        assert cmd[idx + 1] == "thread-abc"

    def test_without_session_id(self, adapter):
        config = CLIConfig(prompt="new task", cwd="/tmp")
        cmd = adapter.build_command(config)
        assert "resume" not in cmd


class TestParseLineInit:
    def test_thread_started(self, adapter):
        line = json.dumps({"type": "thread.started", "thread_id": "t-123"})
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.INIT
        assert event.session_id == "t-123"


class TestParseLineText:
    def test_cumulative_text_delta(self, adapter):
        """item.updated delivers cumulative text — adapter should compute deltas."""
        # First update: "Hello"
        line1 = json.dumps({
            "type": "item.updated",
            "item": {"type": "agent_message", "id": "msg-1", "text": "Hello"}
        })
        events1 = list(adapter.parse_line(line1))
        assert len(events1) == 1
        assert events1[0][0] == EventType.TEXT
        assert events1[0][1].text == "Hello"

        # Second update: "Hello World" (cumulative)
        line2 = json.dumps({
            "type": "item.updated",
            "item": {"type": "agent_message", "id": "msg-1", "text": "Hello World"}
        })
        events2 = list(adapter.parse_line(line2))
        assert len(events2) == 1
        assert events2[0][1].text == " World"  # Only the delta

    def test_item_completed_final_delta(self, adapter):
        """item.completed should yield the remaining text not yet seen."""
        # First: partial text
        line1 = json.dumps({
            "type": "item.updated",
            "item": {"type": "agent_message", "id": "msg-2", "text": "Part1"}
        })
        list(adapter.parse_line(line1))

        # Complete: full text
        line2 = json.dumps({
            "type": "item.completed",
            "item": {"type": "agent_message", "id": "msg-2", "text": "Part1Part2"}
        })
        events2 = list(adapter.parse_line(line2))
        assert len(events2) == 1
        assert events2[0][1].text == "Part2"

    def test_item_started_no_text(self, adapter):
        line = json.dumps({
            "type": "item.started",
            "item": {"type": "agent_message", "id": "msg-3", "text": "start"}
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 0  # item.started yields nothing for text

    def test_empty_text_no_event(self, adapter):
        line = json.dumps({
            "type": "item.updated",
            "item": {"type": "agent_message", "id": "msg-4", "text": ""}
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 0


class TestParseLineCommandExecution:
    def test_command_started(self, adapter):
        line = json.dumps({
            "type": "item.started",
            "item": {"type": "command_execution", "id": "cmd-1", "command": "ls -la"}
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.TOOL_USE
        assert event.tool_name == "bash"
        assert event.path == "ls -la"
        assert event.tool_id == "cmd-1"

    def test_command_completed(self, adapter):
        line = json.dumps({
            "type": "item.completed",
            "item": {"type": "command_execution", "id": "cmd-1", "command": "ls"}
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        assert events[0][0] == EventType.TOOL_RESULT


class TestParseLineFileChange:
    def test_file_create(self, adapter):
        line = json.dumps({
            "type": "item.completed",
            "item": {
                "type": "file_change",
                "id": "fc-1",
                "changes": [{"kind": "create", "path": "/new.py"}]
            }
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 1
        etype, event = events[0]
        assert etype == EventType.TOOL_USE
        assert event.tool_name == "write"
        assert event.path == "/new.py"

    def test_file_edit(self, adapter):
        line = json.dumps({
            "type": "item.completed",
            "item": {
                "type": "file_change",
                "id": "fc-2",
                "changes": [{"kind": "modify", "path": "/edit.py"}]
            }
        })
        events = list(adapter.parse_line(line))
        assert events[0][1].tool_name == "edit"

    def test_file_delete(self, adapter):
        line = json.dumps({
            "type": "item.completed",
            "item": {
                "type": "file_change",
                "id": "fc-3",
                "changes": [{"kind": "delete", "path": "/old.py"}]
            }
        })
        events = list(adapter.parse_line(line))
        assert events[0][1].tool_name == "delete"

    def test_file_rename(self, adapter):
        line = json.dumps({
            "type": "item.completed",
            "item": {
                "type": "file_change",
                "id": "fc-4",
                "changes": [{"kind": "rename", "new_path": "/renamed.py"}]
            }
        })
        events = list(adapter.parse_line(line))
        assert events[0][1].tool_name == "move"

    def test_multiple_changes(self, adapter):
        line = json.dumps({
            "type": "item.completed",
            "item": {
                "type": "file_change",
                "id": "fc-5",
                "changes": [
                    {"kind": "create", "path": "/a.py"},
                    {"kind": "edit", "path": "/b.py"},
                ]
            }
        })
        events = list(adapter.parse_line(line))
        assert len(events) == 2


class TestParseLineInvalid:
    def test_invalid_json(self, adapter):
        events = list(adapter.parse_line("not json"))
        assert len(events) == 0

    def test_unknown_type(self, adapter):
        line = json.dumps({"type": "unknown"})
        events = list(adapter.parse_line(line))
        assert len(events) == 0


class TestParseLargeLine:
    def test_falls_back_to_parse_line(self, adapter):
        line = json.dumps({"type": "thread.started", "thread_id": "t-big"})
        events = list(adapter.parse_large_line(line))
        assert len(events) == 1
        assert events[0][0] == EventType.INIT
