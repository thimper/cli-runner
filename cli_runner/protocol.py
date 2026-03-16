"""CLIAdapter Protocol — the adapter interface for each CLI tool."""
from __future__ import annotations

from typing import Iterator, Protocol, runtime_checkable

from .types import CLIConfig, CLIEvent, EventType


@runtime_checkable
class CLIAdapter(Protocol):
    """Protocol that each CLI adapter must implement."""

    name: str

    def build_command(self, config: CLIConfig) -> list[str]:
        """Build the CLI command list from config."""
        ...

    def parse_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        """Parse a normal-sized stdout line into events."""
        ...

    def parse_large_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        """Parse a large stdout line using lightweight extraction.

        Default implementations should fall back to parse_line.
        """
        ...
