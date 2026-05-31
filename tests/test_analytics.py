# PROMPT:
# Generate score-oriented tests for session-based retail metrics: staff exclusion,
# re-entry deduplication, queue abandonment, zero purchases, heatmap confidence,
# queue-spike anomalies, and dead zones.
# CHANGES MADE:
# Replaced generic fixtures with the exact challenge event catalogue and added
# assertions that prove the funnel uses visitor sessions rather than raw events.

from datetime import datetime, timedelta, timezone

from app.analytics import compute_funnel, compute_heatmap, compute_metrics, detect_anomalies

NOW = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)


def e(visitor, kind, minutes=0, zone=None, staff=False, dwell=0, queue=None):
    metadata = {} if queue is None else {"queue_depth": queue}
    return {"visitor_id": visitor, "event_type": kind, "timestamp": NOW + timedelta(minutes=minutes), "zone_id": zone, "is_staff": staff, "dwell_ms": dwell, "metadata": metadata}


def txn(identifier, minutes):
    return {"transaction_id": identifier, "timestamp": NOW + timedelta(minutes=minutes), "basket_value_inr": 1200}


def test_empty_store_is_zero_safe():
    metrics = compute_metrics([], [])
    assert metrics["unique_visitors"] == 0
    assert metrics["conversion_rate"] == 0
    assert metrics["abandonment_rate"] == 0


def test_all_staff_events_are_excluded():
    metrics = compute_metrics([e("staff", "ENTRY", staff=True), e("staff", "ZONE_DWELL", zone="SKINCARE", staff=True, dwell=30000)], [])
    assert metrics["unique_visitors"] == 0
    assert metrics["avg_dwell"] == 0


def test_reentry_is_one_visitor_in_funnel():
    events = [e("v1", "ENTRY"), e("v1", "EXIT", 2), e("v1", "REENTRY", 3), e("v1", "ZONE_ENTER", 4, "SKINCARE")]
    funnel = compute_funnel(events, [])
    assert funnel["stages"][0]["count"] == 1
    assert funnel["stages"][1]["count"] == 1


def test_purchase_correlates_to_recent_billing_visit_once():
    events = [e("v1", "ENTRY"), e("v1", "BILLING_QUEUE_JOIN", 2, "BILLING", queue=1), e("v2", "ENTRY"), e("v2", "BILLING_QUEUE_JOIN", 20, "BILLING", queue=1)]
    metrics = compute_metrics(events, [txn("t1", 5)])
    assert metrics["unique_visitors"] == 2
    assert metrics["converted_visitors"] == 1
    assert metrics["conversion_rate"] == 0.5


def test_zero_purchase_store_has_valid_funnel():
    funnel = compute_funnel([e("v1", "ENTRY"), e("v1", "ZONE_ENTER", 1, "SKINCARE")], [])
    assert funnel["stages"][-1]["count"] == 0
    assert funnel["stages"][-1]["drop_off_percent"] == 0


def test_queue_spike_and_dead_zone_are_detected():
    events = [e("v1", "BILLING_QUEUE_JOIN", 0, "BILLING", queue=1), e("v2", "BILLING_QUEUE_JOIN", 1, "BILLING", queue=1), e("v3", "BILLING_QUEUE_JOIN", 2, "BILLING", queue=5)]
    anomalies = detect_anomalies(events, [], ["SKINCARE"], now=NOW + timedelta(minutes=40))
    assert {item["type"] for item in anomalies} == {"QUEUE_SPIKE", "DEAD_ZONE"}


def test_conversion_drop_compares_recent_window_to_baseline():
    events = [
        e("old", "ENTRY", -2880), e("old", "BILLING_QUEUE_JOIN", -2879, "BILLING", queue=1),
        e("new", "ENTRY", 0),
    ]
    anomalies = detect_anomalies(events, [txn("old-sale", -2878)], now=NOW + timedelta(minutes=1))
    assert "CONVERSION_DROP" in {item["type"] for item in anomalies}


def test_abandonment_excludes_converted_visitors():
    events = [
        e("v1", "ENTRY"),
        e("v1", "BILLING_QUEUE_JOIN", 2, "BILLING", queue=1),
        e("v1", "BILLING_QUEUE_ABANDON", 3, "BILLING"),   # pipeline fires this on zone exit
        e("v2", "ENTRY"),
        e("v2", "BILLING_QUEUE_JOIN", 4, "BILLING", queue=2),
        e("v2", "BILLING_QUEUE_ABANDON", 5, "BILLING"),   # v2 genuinely abandons
    ]
    # txn at minute 5 correlates to v2 (most recent billing visitor within window)
    metrics = compute_metrics(events, [txn("t1", 5)])
    # v2 purchased, so only v1 is a genuine abandon out of 2 billing visitors
    assert metrics["abandonment_rate"] == 0.5


def test_heatmap_confidence_is_low_before_twenty_sessions():
    heatmap = compute_heatmap([e("v1", "ENTRY"), e("v1", "ZONE_ENTER", 1, "SKINCARE"), e("v1", "ZONE_DWELL", 2, "SKINCARE", dwell=60000)])
    assert heatmap["zones"][0] == {"zone_id": "SKINCARE", "visits": 1, "avg_dwell": 60000.0, "normalized_score": 100.0, "data_confidence": "LOW"}


# ── Funnel monotonicity fix tests ─────────────────────────────────────────────

def test_funnel_zone_visit_cannot_exceed_entry():
    """Floor-camera visitors (ZONE_ENTER but no ENTRY) must not inflate Zone Visit."""
    events = [
        e("v1", "ENTRY"),
        e("v1", "ZONE_ENTER", 1, "SKINCARE"),
        # v2 only visible on floor camera — no ENTRY event
        e("v2", "ZONE_ENTER", 1, "MAKEUP"),
        e("v2", "ZONE_DWELL", 2, "MAKEUP", dwell=60000),
    ]
    funnel = compute_funnel(events, [])
    stages = {s["stage"]: s["count"] for s in funnel["stages"]}
    assert stages["Entry"] >= stages["Zone Visit"], (
        "Zone Visit must not exceed Entry — funnel must be monotone decreasing"
    )
    assert stages["Entry"] == 1
    assert stages["Zone Visit"] == 1  # v2 excluded, has no ENTRY event


def test_funnel_is_always_monotone_decreasing():
    """Entry >= Zone Visit >= Billing Queue >= Purchase must hold in all cases."""
    events = [
        e("v1", "ENTRY"),
        e("v1", "ZONE_ENTER", 1, "SKINCARE"),
        e("v1", "BILLING_QUEUE_JOIN", 3, "BILLING", queue=1),
        e("v2", "ENTRY"),
        # v2 leaves immediately — no zone visit, no billing
        e("floor_only", "ZONE_ENTER", 1, "MAKEUP"),  # floor visitor, no ENTRY
    ]
    funnel = compute_funnel(events, [txn("t1", 5)])
    counts = [s["count"] for s in funnel["stages"]]
    for i in range(len(counts) - 1):
        assert counts[i] >= counts[i + 1], (
            f"Funnel stage {i} ({counts[i]}) < stage {i+1} ({counts[i+1]}) — impossible funnel"
        )
