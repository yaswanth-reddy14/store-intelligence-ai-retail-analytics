from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from .session_manager import SessionManager


class EventGenerator:
    def __init__(self, store_id: str):
        self.store_id = store_id
        self.sessions = SessionManager()
        self.current_zone: dict[str, str | None] = {}
        self.entered: set[str] = set()
        # Only visitors who emitted BILLING_QUEUE_JOIN can later emit BILLING_QUEUE_ABANDON.
        # Without this guard abandonment_rate can exceed 1.0 when queue_depth=0 exits fire.
        self._billing_joiners: set[str] = set()

    def process(self, camera_id: str, visitor_id: str, timestamp: datetime, zone_id: str | None, role: str, is_staff: bool, confidence: float, reidentified: bool = False, queue_depth: int = 0, threshold_direction: str | None = None) -> list[dict]:
        session = self.sessions.touch(visitor_id, timestamp)
        events: list[dict] = []
        if role == "ENTRY" and visitor_id not in self.entered and threshold_direction != "outbound":
            events.append(self._event(camera_id, visitor_id, "REENTRY" if reidentified else "ENTRY", timestamp, None, 0, is_staff, confidence))
            self.entered.add(visitor_id)
        elif role == "ENTRY" and threshold_direction == "outbound" and session.active:
            events.append(self._event(camera_id, visitor_id, "EXIT", timestamp, None, 0, is_staff, confidence))
            session.active = False
            self.entered.discard(visitor_id)  # allow REENTRY detection on next threshold crossing
        elif role == "ENTRY" and threshold_direction == "inbound" and not session.active:
            events.append(self._event(camera_id, visitor_id, "REENTRY", timestamp, None, 0, is_staff, confidence))
            session.active = True
        previous = self.current_zone.get(visitor_id)
        if zone_id != previous:
            if previous:
                entered_at = session.zones.pop(previous, timestamp)
                events.append(self._event(camera_id, visitor_id, "ZONE_EXIT", timestamp, previous, int((timestamp - entered_at).total_seconds() * 1000), is_staff, confidence))
                if previous == "BILLING" and visitor_id in self._billing_joiners:
                    events.append(self._event(camera_id, visitor_id, "BILLING_QUEUE_ABANDON", timestamp, previous, 0, is_staff, confidence))
                    self._billing_joiners.discard(visitor_id)
            if zone_id:
                session.zones[zone_id] = timestamp
                events.append(self._event(camera_id, visitor_id, "ZONE_ENTER", timestamp, zone_id, 0, is_staff, confidence))
                if zone_id == "BILLING" and queue_depth > 0:
                    events.append(self._event(camera_id, visitor_id, "BILLING_QUEUE_JOIN", timestamp, zone_id, 0, is_staff, confidence, {"queue_depth": queue_depth}))
                    self._billing_joiners.add(visitor_id)
            self.current_zone[visitor_id] = zone_id
        if zone_id and zone_id in session.zones:
            dwell_ms = int((timestamp - session.zones[zone_id]).total_seconds() * 1000)
            emitted = session.emitted_dwell.get(zone_id, 0)
            if dwell_ms >= emitted + 30000:
                session.emitted_dwell[zone_id] = dwell_ms
                events.append(self._event(camera_id, visitor_id, "ZONE_DWELL", timestamp, zone_id, dwell_ms, is_staff, confidence))
        return events

    def _event(self, camera_id: str, visitor_id: str, event_type: str, timestamp: datetime, zone_id: str | None, dwell_ms: int, is_staff: bool, confidence: float, metadata: dict | None = None) -> dict:
        metadata = metadata or {}
        metadata["session_seq"] = self.sessions.next_sequence(visitor_id)
        return {"event_id": str(uuid4()), "store_id": self.store_id, "camera_id": camera_id, "visitor_id": visitor_id, "event_type": event_type, "timestamp": timestamp.isoformat().replace("+00:00", "Z"), "zone_id": zone_id, "dwell_ms": dwell_ms, "is_staff": is_staff, "confidence": round(confidence, 4), "metadata": metadata}
