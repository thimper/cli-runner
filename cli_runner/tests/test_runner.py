"""Tests for cli_runner.runner — CLIRunner integration with FakeAdapter."""
import json
from unittest.mock import MagicMock, patch

import pytest

from cli_runner.runner import CLIRunner
from cli_runner.types import (
    CLIConfig,
    DoneEvent,
    EventType,
    InitEvent,
    TextEvent,
    ToolUseEvent,
)


class FakeAdapter:
    """A fake adapter that parses simple JSON lines for testing."""

    name = "Fake"

    def build_command(self, config):
        return ["echo", "fake"]

    def parse_line(self, line):
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            return
        etype = data.get("type")
        if etype == "init":
            yield EventType.INIT, InitEvent(session_id=data.get("session_id", ""))
        elif etype == "text":
            yield EventType.TEXT, TextEvent(text=data.get("text", ""))
        elif etype == "tool_use":
            yield EventType.TOOL_USE, ToolUseEvent(
                tool_id=data.get("tool_id", ""),
                tool_name=data.get("tool_name", ""),
                path=data.get("path", ""),
            )

    def parse_large_line(self, line):
        yield from self.parse_line(line)


def _make_stdout_lines(events):
    """Convert a list of dicts to newline-delimited JSON bytes."""
    return "\n".join(json.dumps(e) for e in events) + "\n"


def _make_mock_process(stdout_text):
    """Create a mock subprocess that yields given stdout lines."""
    import io
    proc = MagicMock()
    proc.stdout = io.BytesIO(stdout_text.encode("utf-8"))
    proc.stderr = io.BytesIO(b"")
    proc.returncode = 0
    proc.pid = 99
    proc.poll.return_value = 0
    proc.wait.return_value = 0
    return proc


class TestCLIRunnerEventDispatch:
    @patch("cli_runner.process.subprocess.Popen")
    def test_events_dispatched_in_order(self, mock_popen):
        events_data = [
            {"type": "init", "session_id": "s123"},
            {"type": "text", "text": "Hello "},
            {"type": "text", "text": "World"},
        ]
        mock_popen.return_value = _make_mock_process(_make_stdout_lines(events_data))

        received = []
        def callback(etype, event):
            received.append((etype, event))

        runner = CLIRunner(FakeAdapter(), callback)
        done = runner.run(CLIConfig(prompt="test", cwd="/tmp"))

        # Should have init + 2 text + done
        types = [r[0] for r in received]
        assert types == [EventType.INIT, EventType.TEXT, EventType.TEXT, EventType.DONE]

    @patch("cli_runner.process.subprocess.Popen")
    def test_session_id_captured(self, mock_popen):
        events_data = [
            {"type": "init", "session_id": "my-session"},
            {"type": "text", "text": "ok"},
        ]
        mock_popen.return_value = _make_mock_process(_make_stdout_lines(events_data))

        runner = CLIRunner(FakeAdapter(), lambda t, e: None)
        done = runner.run(CLIConfig(prompt="test", cwd="/tmp"))

        assert done.session_id == "my-session"


class TestCLIRunnerTextAccumulation:
    @patch("cli_runner.process.subprocess.Popen")
    def test_text_accumulated(self, mock_popen):
        events_data = [
            {"type": "text", "text": "Hello "},
            {"type": "text", "text": "World"},
        ]
        mock_popen.return_value = _make_mock_process(_make_stdout_lines(events_data))

        runner = CLIRunner(FakeAdapter(), lambda t, e: None)
        done = runner.run(CLIConfig(prompt="test", cwd="/tmp"))

        assert done.accumulated_text == "Hello World"


class TestCLIRunnerToolDedup:
    @patch("cli_runner.process.subprocess.Popen")
    def test_duplicate_tool_ids_filtered(self, mock_popen):
        events_data = [
            {"type": "tool_use", "tool_id": "t1", "tool_name": "Edit", "path": "/a.py"},
            {"type": "tool_use", "tool_id": "t1", "tool_name": "Edit", "path": "/a.py"},  # duplicate
            {"type": "tool_use", "tool_id": "t2", "tool_name": "Read", "path": "/b.py"},
        ]
        mock_popen.return_value = _make_mock_process(_make_stdout_lines(events_data))

        received_tools = []
        def callback(etype, event):
            if etype == EventType.TOOL_USE:
                received_tools.append(event.tool_id)

        runner = CLIRunner(FakeAdapter(), callback)
        done = runner.run(CLIConfig(prompt="test", cwd="/tmp"))

        assert received_tools == ["t1", "t2"]
        assert len(done.file_changes) == 2


class TestCLIRunnerCancel:
    @patch("cli_runner.process.subprocess.Popen")
    def test_cancel_sets_flag(self, mock_popen):
        events_data = [{"type": "text", "text": "start"}]
        mock_popen.return_value = _make_mock_process(_make_stdout_lines(events_data))

        runner = CLIRunner(FakeAdapter(), lambda t, e: None)
        runner._cancelled = True  # Simulate cancel
        done = runner.run(CLIConfig(prompt="test", cwd="/tmp"))

        assert done.cancelled is True


class TestCLIRunnerDoneEvent:
    @patch("cli_runner.process.subprocess.Popen")
    def test_done_event_has_exit_code(self, mock_popen):
        mock_proc = _make_mock_process('{"type": "text", "text": "ok"}\n')
        mock_proc.returncode = 0
        mock_popen.return_value = mock_proc

        done_events = []
        def callback(etype, event):
            if etype == EventType.DONE:
                done_events.append(event)

        runner = CLIRunner(FakeAdapter(), callback)
        done = runner.run(CLIConfig(prompt="test", cwd="/tmp"))

        assert done.exit_code == 0
        assert len(done_events) == 1
        assert done_events[0] is done

    @patch("cli_runner.process.subprocess.Popen")
    def test_done_includes_stderr(self, mock_popen):
        import io
        proc = MagicMock()
        proc.stdout = io.BytesIO(b'{"type": "text", "text": "ok"}\n')
        proc.stderr = io.BytesIO(b"some warning\n")
        proc.returncode = 0
        proc.pid = 99
        proc.poll.return_value = 0
        proc.wait.return_value = 0
        mock_popen.return_value = proc

        runner = CLIRunner(FakeAdapter(), lambda t, e: None)
        done = runner.run(CLIConfig(prompt="test", cwd="/tmp"))

        assert len(done.stderr_lines) >= 1
        assert "some warning" in done.stderr_lines[0]


class TestCLIRunnerEmptyOutput:
    @patch("cli_runner.process.subprocess.Popen")
    def test_empty_stdout(self, mock_popen):
        mock_popen.return_value = _make_mock_process("")

        runner = CLIRunner(FakeAdapter(), lambda t, e: None)
        done = runner.run(CLIConfig(prompt="test", cwd="/tmp"))

        assert done.accumulated_text == ""
        assert done.file_changes == []
