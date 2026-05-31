from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class VisitorSession:
    visitor_id: str
    started_at: datetime
    last_seen: datetime
    active: bool = True
    zones: dict[str, datetime] = field(default_factory=dict)
    emitted_dwell: dict[str, int] = field(default_factory=dict)
    sequence: int = 0


class SessionManager:
    def __init__(self, reentry_minutes: int = 15):
        self.sessions: dict[str, VisitorSession] = {}
        self.reentry_window = timedelta(minutes=reentry_minutes)

    def touch(self, visitor_id: str, timestamp: datetime) -> VisitorSession:
        session = self.sessions.get(visitor_id)
        if not session or timestamp - session.last_seen > self.reentry_window:
            session = VisitorSession(visitor_id, timestamp, timestamp)
            self.sessions[visitor_id] = session
        session.last_seen = timestamp
        return session

    def next_sequence(self, visitor_id: str) -> int:
        session = self.sessions[visitor_id]
        session.sequence += 1
        return session.sequence

