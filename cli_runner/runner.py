"""CLIRunner — orchestrator that ties adapter + process + watchdog together."""
from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from .process import SubprocessRunner
from .types import (
    CLIConfig,
    DoneEvent,
    EventType,
    InitEvent,
    TextEvent,
    ToolUseEvent,
)
from .watchdog import Watchdog

if TYPE_CHECKING:
    from .protocol import CLIAdapter
    from .types import EventCallback


class CLIRunner:
    """Orchestrates a CLI run: spawns the process, parses output via the adapter,
    and dispatches events through the callback."""

    def __init__(self, adapter: CLIAdapter, callback: EventCallback) -> None:
        self.adapter = adapter
        self.callback = callback
        self._subprocess = SubprocessRunner()
        self._watchdog: Watchdog | None = None
        self._cancelled = False
        self._timed_out = False

    @property
    def process(self) -> subprocess.Popen | None:
        """The underlying subprocess, if running."""
        return self._subprocess.process

    def cancel(self) -> None:
        """Cancel the running process."""
        self._cancelled = True
        self._subprocess.cancel()

    def run(self, config: CLIConfig) -> DoneEvent:
        """Run the CLI synchronously, dispatching events via callback. Returns DoneEvent."""
        cmd = self.adapter.build_command(config)
        accumulated_text = ""
        session_id: str | None = None
        file_changes: list[dict] = []
        processed_tool_ids: set[str] = set()

        # Setup watchdog
        def _on_timeout(label: str) -> None:
            self._timed_out = True
            print(f"[{self.adapter.name}] Watchdog ({label}): timeout, killing", flush=True)
            self._subprocess.cancel()

        self._watchdog = Watchdog(
            startup_timeout=config.startup_timeout,
            stale_timeout=config.stale_timeout,
            on_timeout=_on_timeout,
        )

        try:
            stdin_data = None
            get_stdin = getattr(self.adapter, "get_stdin_data", None)
            if callable(get_stdin):
                stdin_data = get_stdin(config)
            self._subprocess.start(
                cmd, config.cwd, label=self.adapter.name, env=config.env,
                stdin_data=stdin_data,
            )
            self._watchdog.start()

            for raw_line in self._subprocess.stdout_lines():
                line = raw_line.strip()
                if not line:
                    continue

                self._watchdog.ping()
                line_len = len(line)

                # Choose parser based on line size
                if line_len > config.large_line_threshold:
                    events = self.adapter.parse_large_line(line)
                else:
                    events = self.adapter.parse_line(line)

                for event_type, event in events:
                    # Capture session_id from init events
                    if event_type == EventType.INIT and isinstance(event, InitEvent):
                        session_id = event.session_id

                    # Deduplicate tool_use by tool_id
                    if event_type == EventType.TOOL_USE and isinstance(event, ToolUseEvent):
                        if event.tool_id and event.tool_id in processed_tool_ids:
                            continue
                        if event.tool_id:
                            processed_tool_ids.add(event.tool_id)
                        # Collect file changes
                        file_changes.append({
                            "type": event.tool_name.lower(),
                            "path": event.path[:100],
                            "parameters": event.parameters,
                        })

                    # Accumulate text
                    if event_type == EventType.TEXT and isinstance(event, TextEvent):
                        accumulated_text += event.text

                    self.callback(event_type, event)

            self._subprocess.wait()

        except Exception as e:
            import logging
            logging.getLogger(__name__).exception(
                "[%s] CLIRunner error: %s", self.adapter.name, e
            )
            from .types import ErrorEvent
            self.callback(EventType.ERROR, ErrorEvent(message=str(e)))
        finally:
            self._watchdog.stop()
            self._subprocess.cleanup()

        exit_code = (
            self._subprocess.process.returncode
            if self._subprocess.process is not None
            else None
        )

        done = DoneEvent(
            accumulated_text=accumulated_text,
            session_id=session_id,
            exit_code=exit_code,
            cancelled=self._cancelled,
            timed_out=self._timed_out,
            stderr_lines=self._subprocess.stderr_lines,
            file_changes=file_changes,
        )
        self.callback(EventType.DONE, done)
        return done
