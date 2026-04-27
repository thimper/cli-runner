"""SubprocessRunner — spawn, pipe, stderr drain, and cancel logic."""
from __future__ import annotations

import io
import os
import signal
import subprocess
import threading
import time
from typing import Iterator


class SubprocessRunner:
    """Manages a subprocess with stdout/stderr piping and graceful cancellation."""

    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.stderr_lines: list[str] = []
        self._stderr_thread: threading.Thread | None = None
        self._label: str = "CLI"

    def start(self, cmd: list[str], cwd: str, label: str = "CLI",
              env: dict[str, str] | None = None,
              stdin_data: str | None = None) -> subprocess.Popen:
        """Spawn the subprocess with stdout/stderr pipes and start stderr drain.

        If stdin_data is provided, opens stdin=PIPE and writes it in a background
        thread (avoids blocking when data is larger than the pipe buffer)."""
        self._label = label
        popen_env = None
        if env:
            popen_env = {**os.environ, **env}

        self.process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE if stdin_data is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            start_new_session=True,
            env=popen_env,
        )

        if stdin_data is not None:
            threading.Thread(
                target=self._write_stdin,
                args=(stdin_data,),
                daemon=True,
            ).start()

        self.stderr_lines = []
        self._stderr_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stderr_thread.start()
        return self.process

    def _write_stdin(self, data: str) -> None:
        """Write data to child stdin and close. Runs in a thread to avoid
        blocking on large prompts (pipe buffer is typically 64KiB)."""
        if self.process is None or self.process.stdin is None:
            return
        try:
            self.process.stdin.write(data.encode("utf-8"))
        except (BrokenPipeError, OSError):
            pass
        finally:
            try:
                self.process.stdin.close()
            except Exception:
                pass

    def _drain_stderr(self) -> None:
        """Read stderr in background so pipe doesn't block and errors are captured."""
        try:
            for raw_line in self.process.stderr:
                line = (
                    raw_line.decode("utf-8", errors="replace").strip()
                    if isinstance(raw_line, bytes)
                    else raw_line.strip()
                )
                if line:
                    self.stderr_lines.append(line[:500])
                    print(f"[{self._label} stderr] {line[:300]}", flush=True)
        except Exception:
            pass

    def stdout_lines(self) -> Iterator[str]:
        """Yield decoded stdout lines from the process."""
        if self.process is None or self.process.stdout is None:
            return
        reader = io.TextIOWrapper(self.process.stdout, encoding="utf-8", errors="replace")
        try:
            for line in reader:
                yield line
        finally:
            try:
                reader.close()
            except Exception:
                pass

    def cancel(self) -> None:
        """Gracefully cancel: SIGTERM → wait 5s → SIGKILL (kills process group)."""
        if self.process is None or self.process.poll() is not None:
            return
        try:
            pgid = os.getpgid(self.process.pid)
            os.killpg(pgid, signal.SIGTERM)
            # Wait up to 5 seconds for graceful shutdown
            for _ in range(50):
                if self.process.poll() is not None:
                    break
                time.sleep(0.1)
            # Force kill if still alive
            if self.process.poll() is None:
                os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, OSError):
            pass

    def cleanup(self) -> None:
        """Close pipes and join stderr thread."""
        if self.process is not None:
            for pipe in (self.process.stdout, self.process.stderr):
                if pipe:
                    try:
                        pipe.close()
                    except Exception:
                        pass
        if self._stderr_thread is not None:
            try:
                self._stderr_thread.join(timeout=5)
            except Exception:
                pass

    def wait(self) -> int | None:
        """Wait for process to finish and return exit code."""
        if self.process is None:
            return None
        self.process.wait()
        return self.process.returncode
