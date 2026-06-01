"""Local acceptance assertions mirroring the public challenge contract."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from app.analytics import compute_funnel, compute_metrics


NOW = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)


def _e(visitor, kind, minutes=0, zone=None, staff=False, dwell=0, queue=None):
    metadata = {} if queue is None else {"queue_depth": queue}
    return {
        "visitor_id": visitor, "event_type": kind,
        "timestamp": NOW + timedelta(minutes=minutes),
        "zone_id": zone, "is_staff": staff, "dwell_ms": dwell, "metadata": metadata,
    }


def _txn(tid, minutes):
    return {"transaction_id": tid, "timestamp": NOW + timedelta(minutes=minutes), "basket_value_inr": 1200}


def run():
    # ── 1. Empty store returns zero metrics ──────────────────────────────────
    empty = compute_metrics([], [])
    assert empty["unique_visitors"] == 0
    assert empty["conversion_rate"] == 0

    # ── 2. Funnel ends with Purchase stage ───────────────────────────────────
    assert compute_funnel([], [])["stages"][-1]["stage"] == "Purchase"

    # ── 3. Idempotency: duplicate events must not double-count visitors ──────
    ev_id = str(uuid4())
    entry = _e("v1", "ENTRY")
    # Inject same logical event twice — analytics deduplication is at ingest layer;
    # here we verify that two identical visitor rows still count as one unique visitor.
    metrics = compute_metrics([entry, entry], [])
    assert metrics["unique_visitors"] == 1, "Duplicate event must not inflate unique_visitors"

    # ── 4. Staff exclusion: staff events must not appear in customer metrics ─
    staff_events = [
        _e("staff1", "ENTRY", staff=True),
        _e("staff1", "ZONE_DWELL", 1, "SKINCARE", staff=True, dwell=60000),
    ]
    m = compute_metrics(staff_events, [])
    assert m["unique_visitors"] == 0, "Staff must be excluded from unique_visitors"
    assert m["avg_dwell"] == 0, "Staff dwell must not count toward avg_dwell"

    # ── 5. Funnel is monotone decreasing ─────────────────────────────────────
    events = [
        _e("v1", "ENTRY"),
        _e("v1", "ZONE_ENTER", 1, "SKINCARE"),
        _e("v1", "BILLING_QUEUE_JOIN", 3, "BILLING", queue=1),
        _e("v2", "ENTRY"),
        _e("floor_only", "ZONE_ENTER", 1, "MAKEUP"),  # no ENTRY — must be excluded
    ]
    stages = compute_funnel(events, [_txn("t1", 5)])["stages"]
    counts = [s["count"] for s in stages]
    for i in range(len(counts) - 1):
        assert counts[i] >= counts[i + 1], (
            f"Funnel must be monotone: stage {stages[i]['stage']} ({counts[i]}) "
            f"< {stages[i+1]['stage']} ({counts[i+1]})"
        )

    # ── 6. Re-entry: same visitor counted once in funnel ─────────────────────
    reentry_events = [
        _e("v1", "ENTRY"),
        _e("v1", "ZONE_ENTER", 1, "SKINCARE"),
        _e("v1", "EXIT", 2),
        _e("v1", "REENTRY", 3),
        _e("v1", "ZONE_ENTER", 4, "SKINCARE"),
    ]
    funnel = compute_funnel(reentry_events, [])
    entry_stage = next(s for s in funnel["stages"] if s["stage"] == "Entry")
    assert entry_stage["count"] == 1, "Re-entering visitor must count as one unique entry"

    # ── 7. Zero-purchase store: funnel Purchase stage is 0, not null ─────────
    no_purchase_funnel = compute_funnel(
        [_e("v1", "ENTRY"), _e("v1", "ZONE_ENTER", 1, "SKINCARE")], []
    )
    purchase_stage = next(s for s in no_purchase_funnel["stages"] if s["stage"] == "Purchase")
    assert purchase_stage["count"] == 0, "Zero purchases must return count=0, not null/error"
    assert purchase_stage["drop_off_percent"] == 0.0

    print("Acceptance assertions passed (7/7)")


if __name__ == "__main__":
    run()
