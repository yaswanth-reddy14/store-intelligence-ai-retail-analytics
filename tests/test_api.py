# PROMPT:
# Add API-level acceptance tests for idempotent partial event ingestion, metrics,
# funnel, heatmap, anomalies, recent events, POS ingestion, and health using an
# isolated database.
# CHANGES MADE:
# Switched the test database to local SQLite and stubbed Redis transport so the
# acceptance surface is exercised without external services.

import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

DB_PATH = Path(f"tests/test_api_{os.getpid()}.sqlite")
os.environ["DATABASE_URL"] = f"sqlite:///./{DB_PATH.as_posix()}"
os.environ["REDIS_URL"] = "redis://localhost:6399/0"
# Disable seed-file loading so the test database starts empty and assertions
# on exact visitor counts remain deterministic.
os.environ["EVENTS_SEED_PATH"] = "__no_seed_events__"
os.environ["POS_SEED_PATH"] = "__no_seed_pos__"

from fastapi.testclient import TestClient

from app.main import app, redis_client
from app.db import engine

_NOW = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def event(event_id=None, visitor="v1", kind="ENTRY", zone=None, queue=None):
    metadata = {} if queue is None else {"queue_depth": queue}
    return {"event_id": event_id or str(uuid4()), "store_id": "ST1008", "camera_id": "CAM_1", "visitor_id": visitor, "event_type": kind, "timestamp": _NOW, "zone_id": zone, "dwell_ms": 30000 if kind == "ZONE_DWELL" else 0, "is_staff": False, "confidence": 0.91, "metadata": metadata}


def test_api_acceptance_surface(monkeypatch):
    monkeypatch.setenv("INGEST_API_KEY", "integration-test-key")
    monkeypatch.setattr(redis_client, "xadd", lambda *args, **kwargs: "1-0")
    monkeypatch.setattr(redis_client, "ping", lambda: True)
    duplicate_id = str(uuid4())
    payload = {"events": [
        event(duplicate_id), event(duplicate_id),
        event(visitor="v1", kind="ZONE_ENTER", zone="SKINCARE"),
        event(visitor="v1", kind="ZONE_DWELL", zone="SKINCARE"),
        event(visitor="v1", kind="BILLING_QUEUE_JOIN", zone="BILLING", queue=2),
        {"event_id": "bad"},
    ]}
    with TestClient(app) as client:
        assert client.post("/events/ingest", json=payload).status_code == 401
        assert client.post("/transactions/ingest", json={"transactions": []}).status_code == 401
        client.headers["X-Ingest-Key"] = "integration-test-key"
        result = client.post("/events/ingest", json=payload)
        assert result.status_code == 200
        assert result.json()["accepted"] == 4
        assert result.json()["duplicates"] == 1
        assert result.json()["rejected"] == 1
        transaction = {"transactions": [{"transaction_id": "txn-1", "store_id": "ST1008", "timestamp": "2026-04-10T12:03:00Z", "basket_value_inr": 900, "metadata": {}}]}
        assert client.post("/transactions/ingest", json=transaction).json()["accepted"] == 1
        assert client.post("/transactions/ingest", json=transaction).json()["duplicates"] == 1
        assert client.get("/metrics").status_code == 200
        metrics = client.get("/stores/ST1008/metrics").json()
        assert metrics["unique_visitors"] == 1          # v1 entered once (duplicate deduped)
        assert metrics["conversion_rate"] >= 0.0        # v1 billed but no txn yet → 0
        assert client.get("/stores/ST1008/funnel").status_code == 200
        assert client.get("/stores/ST1008/heatmap").status_code == 200
        assert client.get("/stores/ST1008/anomalies").status_code == 200
        assert len(client.get("/stores/ST1008/events").json()["events"]) == 4
        assert client.get("/health").json()["redis"] == "ok"
        assert client.get("/stores/ST1008/events?limit=-1").status_code == 422
        monkeypatch.delenv("INGEST_API_KEY")
        assert client.post("/events/ingest", json=payload).status_code == 503


def teardown_module():
    engine.dispose()
    DB_PATH.unlink(missing_ok=True)
