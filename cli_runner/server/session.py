"""In-memory session manager: OpenAI user field -> CLI session_id."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


_TTL_SECONDS = 24 * 60 * 60  # 24 hours


@dataclass
class SessionEntry:
    session_id: str
    model: str
    created_at: float = field(default_factory=time.time)
    last_used_at: float = field(default_factory=time.time)

    def touch(self) -> None:
        self.last_used_at = time.time()

    @property
    def expired(self) -> bool:
        return (time.time() - self.last_used_at) > _TTL_SECONDS


class SessionManager:
    """Maps user identifiers to CLI session IDs."""

    def __init__(self) -> None:
        self._sessions: dict[str, SessionEntry] = {}

    def get(self, user: str) -> SessionEntry | None:
        entry = self._sessions.get(user)
        if entry is None:
            return None
        if entry.expired:
            del self._sessions[user]
            return None
        entry.touch()
        return entry

    def set(self, user: str, session_id: str, model: str) -> SessionEntry:
        entry = SessionEntry(session_id=session_id, model=model)
        self._sessions[user] = entry
        return entry

    def cleanup(self) -> int:
        """Remove expired sessions. Returns count removed."""
        expired = [k for k, v in self._sessions.items() if v.expired]
        for k in expired:
            del self._sessions[k]
        return len(expired)
