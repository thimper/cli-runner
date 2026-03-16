"""Tests for cli_runner.process — SubprocessRunner lifecycle with mock Popen."""
import io
import threading
from unittest.mock import MagicMock, patch

import pytest

from cli_runner.process import SubprocessRunner


def _make_mock_process(stdout_data=b"", stderr_data=b"", returncode=0):
    """Create a mock Popen with readable stdout/stderr."""
    proc = MagicMock()
    proc.stdout = io.BytesIO(stdout_data)
    proc.stderr = io.BytesIO(stderr_data)
    proc.returncode = returncode
    proc.pid = 12345
    proc.poll.return_value = returncode
    proc.wait.return_value = returncode
    return proc


class TestSubprocessRunnerStart:
    @patch("cli_runner.process.subprocess.Popen")
    def test_start_spawns_process(self, mock_popen):
        mock_proc = _make_mock_process()
        mock_popen.return_value = mock_proc

        runner = SubprocessRunner()
        result = runner.start(["echo", "hi"], cwd="/tmp", label="Test")

        assert result is mock_proc
        assert runner.process is mock_proc
        mock_popen.assert_called_once()
        call_kwargs = mock_popen.call_args
        assert call_kwargs[1]["cwd"] == "/tmp"
        assert call_kwargs[1]["start_new_session"] is True

    @patch("cli_runner.process.subprocess.Popen")
    def test_start_with_env(self, mock_popen):
        mock_proc = _make_mock_process()
        mock_popen.return_value = mock_proc

        runner = SubprocessRunner()
        runner.start(["cmd"], cwd="/tmp", env={"MY_VAR": "1"})

        call_kwargs = mock_popen.call_args
        assert "MY_VAR" in call_kwargs[1]["env"]


class TestStderrDrain:
    @patch("cli_runner.process.subprocess.Popen")
    def test_stderr_is_captured(self, mock_popen):
        stderr_data = b"warning: something\nerror: bad\n"
        mock_proc = _make_mock_process(stderr_data=stderr_data)
        mock_popen.return_value = mock_proc

        runner = SubprocessRunner()
        runner.start(["cmd"], cwd="/tmp")

        # Wait for stderr thread to finish reading
        runner._stderr_thread.join(timeout=2)

        assert len(runner.stderr_lines) == 2
        assert "warning: something" in runner.stderr_lines[0]
        assert "error: bad" in runner.stderr_lines[1]

    @patch("cli_runner.process.subprocess.Popen")
    def test_stderr_lines_truncated(self, mock_popen):
        long_line = b"x" * 1000 + b"\n"
        mock_proc = _make_mock_process(stderr_data=long_line)
        mock_popen.return_value = mock_proc

        runner = SubprocessRunner()
        runner.start(["cmd"], cwd="/tmp")
        runner._stderr_thread.join(timeout=2)

        assert len(runner.stderr_lines) == 1
        assert len(runner.stderr_lines[0]) == 500  # truncated to 500


class TestStdoutLines:
    @patch("cli_runner.process.subprocess.Popen")
    def test_yields_decoded_lines(self, mock_popen):
        stdout_data = b'{"type": "init"}\n{"type": "text"}\n'
        mock_proc = _make_mock_process(stdout_data=stdout_data)
        mock_popen.return_value = mock_proc

        runner = SubprocessRunner()
        runner.start(["cmd"], cwd="/tmp")

        lines = list(runner.stdout_lines())
        assert len(lines) == 2
        assert '{"type": "init"}' in lines[0]

    def test_no_process_yields_nothing(self):
        runner = SubprocessRunner()
        assert list(runner.stdout_lines()) == []


class TestCancel:
    @patch("cli_runner.process.os.killpg")
    @patch("cli_runner.process.os.getpgid", return_value=99)
    @patch("cli_runner.process.subprocess.Popen")
    def test_cancel_sends_sigterm(self, mock_popen, mock_getpgid, mock_killpg):
        mock_proc = _make_mock_process()
        mock_proc.poll.return_value = None  # Process still running initially
        # After SIGTERM, process exits
        call_count = [0]
        def poll_side_effect():
            call_count[0] += 1
            return 0 if call_count[0] > 2 else None
        mock_proc.poll.side_effect = poll_side_effect
        mock_popen.return_value = mock_proc

        runner = SubprocessRunner()
        runner.start(["cmd"], cwd="/tmp")
        runner.cancel()

        # Should have sent SIGTERM
        import signal
        mock_killpg.assert_any_call(99, signal.SIGTERM)

    def test_cancel_no_process(self):
        """Cancel on a runner with no process should not raise."""
        runner = SubprocessRunner()
        runner.cancel()  # should not raise


class TestCleanup:
    @patch("cli_runner.process.subprocess.Popen")
    def test_cleanup_closes_pipes(self, mock_popen):
        mock_proc = _make_mock_process()
        # Replace BytesIO pipes with MagicMock so close() is trackable
        mock_stdout = MagicMock()
        mock_stderr = MagicMock()
        # Make stderr iterable (empty) so drain thread finishes
        mock_stderr.__iter__ = MagicMock(return_value=iter([]))
        mock_proc.stdout = mock_stdout
        mock_proc.stderr = mock_stderr
        mock_popen.return_value = mock_proc

        runner = SubprocessRunner()
        runner.start(["cmd"], cwd="/tmp")
        runner._stderr_thread.join(timeout=2)
        runner.cleanup()

        mock_stdout.close.assert_called()
        mock_stderr.close.assert_called()


class TestWait:
    @patch("cli_runner.process.subprocess.Popen")
    def test_wait_returns_exit_code(self, mock_popen):
        mock_proc = _make_mock_process(returncode=42)
        mock_popen.return_value = mock_proc

        runner = SubprocessRunner()
        runner.start(["cmd"], cwd="/tmp")
        code = runner.wait()
        assert code == 42

    def test_wait_no_process(self):
        runner = SubprocessRunner()
        assert runner.wait() is None
