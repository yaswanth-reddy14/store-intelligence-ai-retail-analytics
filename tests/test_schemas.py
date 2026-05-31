# PROMPT:
# Generate schema-level assertions for the exact challenge event envelope and
# malformed-event rejection.
# CHANGES MADE:
# Added UUIDv4 validation and timezone-aware timestamps to match ingest rules.

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas import EventIn


def valid_event():
    return {"event_id": str(uuid4()), "store_id": "ST1008", "camera_id": "CAM_1", "visitor_id": "VIS_1", "event_type": "ENTRY", "timestamp": "2026-04-10T12:00:00Z", "zone_id": None, "dwell_ms": 0, "is_staff": False, "confidence": 0.91, "metadata": {}}


def test_schema_accepts_exact_event_envelope():
    event = EventIn.model_validate(valid_event())
    assert event.event_type == "ENTRY"


def test_schema_rejects_missing_zone_for_dwell():
    event = valid_event()
    event.update({"event_type": "ZONE_DWELL", "dwell_ms": 30000})
    with pytest.raises(ValidationError):
        EventIn.model_validate(event)


def test_schema_rejects_naive_timestamp():
    event = valid_event()
    event["timestamp"] = "2026-04-10T12:00:00"
    with pytest.raises(ValidationError):
        EventIn.model_validate(event)

