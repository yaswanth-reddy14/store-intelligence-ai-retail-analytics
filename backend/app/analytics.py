from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

BILLING_ZONE = "BILLING"


def _get(obj: Any, key: str, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def _non_staff(events: Iterable[Any]) -> list[Any]:
    return [event for event in events if not _get(event, "is_staff", False)]


def correlate_purchases(events: Iterable[Any], transactions: Iterable[Any], window_minutes: int = 5) -> dict[str, str]:
    candidates = sorted(
        (
            (_get(event, "timestamp"), _get(event, "visitor_id"))
            for event in _non_staff(events)
            if _get(event, "event_type") in {"BILLING_QUEUE_JOIN", "ZONE_ENTER"}
            and _get(event, "zone_id") == BILLING_ZONE
        ),
        reverse=True,
    )
    converted: dict[str, str] = {}
    used_visitors: set[str] = set()
    window = timedelta(minutes=window_minutes)
    for transaction in sorted(transactions, key=lambda item: _get(item, "timestamp")):
        txn_time = _get(transaction, "timestamp")
        for seen_at, visitor_id in candidates:
            if visitor_id in used_visitors or seen_at > txn_time:
                continue
            if txn_time - seen_at <= window:
                converted[_get(transaction, "transaction_id")] = visitor_id
                used_visitors.add(visitor_id)
                break
    return converted


def compute_metrics(events: Iterable[Any], transactions: Iterable[Any]) -> dict[str, Any]:
    events = _non_staff(events)
    transactions = list(transactions)
    visitors = {_get(event, "visitor_id") for event in events if _get(event, "event_type") in {"ENTRY", "REENTRY"}}
    purchases = correlate_purchases(events, transactions)
    dwell_by_zone: dict[str, list[int]] = defaultdict(list)
    for event in events:
        if _get(event, "event_type") == "ZONE_DWELL" and _get(event, "zone_id"):
            dwell_by_zone[_get(event, "zone_id")].append(_get(event, "dwell_ms", 0))
    avg_dwell_per_zone = {
        zone: round(sum(values) / len(values), 2) for zone, values in sorted(dwell_by_zone.items())
    }
    latest_queue_depth = 0
    queue_events = [event for event in events if _get(event, "event_type") == "BILLING_QUEUE_JOIN"]
    if queue_events:
        latest = max(queue_events, key=lambda event: _get(event, "timestamp"))
        latest_queue_depth = int(_get(latest, "event_metadata", _get(latest, "metadata", {})).get("queue_depth", 0) or 0)
    joins = len({_get(event, "visitor_id") for event in queue_events})
    converted_visitor_ids = set(purchases.values())
    abandons = len(
        {_get(event, "visitor_id") for event in events
         if _get(event, "event_type") == "BILLING_QUEUE_ABANDON"
         and _get(event, "visitor_id") not in converted_visitor_ids}
    )
    dwell_values = [value for values in dwell_by_zone.values() for value in values]
    return {
        "unique_visitors": len(visitors),
        "active_visitors": _active_visitors(events),
        "converted_visitors": len(set(purchases.values())),
        "conversion_rate": round(len(set(purchases.values())) / len(visitors), 4) if visitors else 0.0,
        "avg_dwell": round(sum(dwell_values) / len(dwell_values), 2) if dwell_values else 0.0,
        "avg_dwell_per_zone": avg_dwell_per_zone,
        "queue_depth": latest_queue_depth,
        "abandonment_rate": round(abandons / joins, 4) if joins else 0.0,
        "revenue": round(sum(float(_get(txn, "basket_value_inr", 0)) for txn in transactions), 2),
    }


def _active_visitors(events: Iterable[Any]) -> int:
    active: set[str] = set()
    for event in sorted(events, key=lambda item: _get(item, "timestamp")):
        visitor_id = _get(event, "visitor_id")
        if _get(event, "event_type") in {"ENTRY", "REENTRY"}:
            active.add(visitor_id)
        elif _get(event, "event_type") == "EXIT":
            active.discard(visitor_id)
    return len(active)


def compute_funnel(events: Iterable[Any], transactions: Iterable[Any]) -> dict[str, Any]:
    events = _non_staff(events)
    # Pre-compute the entry set so every downstream stage is a subset of it.
    # Floor-camera visitors have zone events but no ENTRY event — without this
    # intersection the Zone Visit count can exceed Entry count, producing an
    # impossible funnel (negative drop-off silently clamped to 0).
    entry_visitors = {
        _get(event, "visitor_id")
        for event in events
        if _get(event, "event_type") in {"ENTRY", "REENTRY"}
    }
    stages = [
        ("Entry", {"ENTRY", "REENTRY"}, None),
        ("Zone Visit", {"ZONE_ENTER", "ZONE_DWELL"}, None),
        ("Billing Queue", {"BILLING_QUEUE_JOIN", "ZONE_ENTER"}, BILLING_ZONE),
    ]
    output = []
    previous = None
    for label, types, zone in stages:
        raw = {
            _get(event, "visitor_id")
            for event in events
            if _get(event, "event_type") in types and (zone is None or _get(event, "zone_id") == zone)
        }
        # Constrain post-Entry stages to visitors who were counted at Entry.
        visitors = raw if label == "Entry" else raw & entry_visitors
        count = len(visitors)
        drop_off = round((previous - count) / previous * 100, 2) if previous else 0.0
        output.append({"stage": label, "count": count, "drop_off_percent": max(0.0, drop_off)})
        previous = count
    # Restrict conversions to visitors who were counted at Entry so the funnel
    # remains monotone even when cross-camera re-ID assigns a billing visitor a
    # different visitor_id than the entry camera observed.
    converted_ids = set(correlate_purchases(events, transactions).values()) & entry_visitors
    purchased = min(len(converted_ids), previous) if previous is not None else 0
    drop_off = round((previous - purchased) / previous * 100, 2) if previous else 0.0
    output.append({"stage": "Purchase", "count": purchased, "drop_off_percent": max(0.0, drop_off)})
    return {"stages": output}


def compute_heatmap(events: Iterable[Any]) -> dict[str, Any]:
    events = _non_staff(events)
    zones: dict[str, dict[str, Any]] = defaultdict(lambda: {"visitors": set(), "dwell": []})
    for event in events:
        zone = _get(event, "zone_id")
        if not zone:
            continue
        if _get(event, "event_type") in {"ZONE_ENTER", "ZONE_DWELL", "BILLING_QUEUE_JOIN"}:
            zones[zone]["visitors"].add(_get(event, "visitor_id"))
        if _get(event, "event_type") == "ZONE_DWELL":
            zones[zone]["dwell"].append(_get(event, "dwell_ms", 0))
    max_visits = max((len(item["visitors"]) for item in zones.values()), default=0)
    session_count = len({_get(event, "visitor_id") for event in events if _get(event, "event_type") in {"ENTRY", "REENTRY"}})
    return {
        "zones": [
            {
                "zone_id": zone,
                "visits": len(item["visitors"]),
                "avg_dwell": round(sum(item["dwell"]) / len(item["dwell"]), 2) if item["dwell"] else 0.0,
                "normalized_score": round(len(item["visitors"]) / max_visits * 100, 2) if max_visits else 0.0,
                "data_confidence": "HIGH" if session_count >= 20 else "LOW",
            }
            for zone, item in sorted(zones.items())
        ]
    }


def _to_utc(ts: Any) -> datetime:
    """Normalize naive datetimes (SQLite) and aware datetimes (PostgreSQL) to UTC."""
    if not isinstance(ts, datetime):
        return ts
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def detect_anomalies(
    events: Iterable[Any],
    transactions: Iterable[Any],
    known_zones: Iterable[str] = (),
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    events = _non_staff(events)
    transactions = list(transactions)
    anomalies: list[dict[str, Any]] = []
    queue_events = [event for event in events if _get(event, "event_type") == "BILLING_QUEUE_JOIN"]
    depths = [
        int(_get(event, "event_metadata", _get(event, "metadata", {})).get("queue_depth", 0) or 0)
        for event in queue_events
    ]
    if depths:
        baseline = sum(depths[:-1]) / len(depths[:-1]) if len(depths) > 1 else 0
        if baseline > 0 and depths[-1] > 2 * baseline:
            anomalies.append(_anomaly("QUEUE_SPIKE", "CRITICAL", f"Queue depth {depths[-1]} exceeds twice the rolling average.", "Open another billing counter and route floor staff to the queue."))
    current_cutoff = now - timedelta(days=1)
    current_events = [event for event in events if _to_utc(_get(event, "timestamp")) >= current_cutoff]
    baseline_events = [event for event in events if _to_utc(_get(event, "timestamp")) < current_cutoff]
    current_transactions = [txn for txn in transactions if _to_utc(_get(txn, "timestamp")) >= current_cutoff]
    baseline_transactions = [txn for txn in transactions if _to_utc(_get(txn, "timestamp")) < current_cutoff]
    current_rate = compute_metrics(current_events, current_transactions)["conversion_rate"]
    baseline_rate = compute_metrics(baseline_events, baseline_transactions)["conversion_rate"]
    if baseline_rate > 0 and current_rate < 0.7 * baseline_rate:
        anomalies.append(_anomaly("CONVERSION_DROP", "WARN", f"Conversion rate {current_rate:.1%} is below 70% of the rolling baseline.", "Review staffing, queue friction, and product availability."))
    cutoff = now - timedelta(minutes=30)
    recent_zones = {_get(event, "zone_id") for event in events if _to_utc(_get(event, "timestamp")) >= cutoff}
    for zone in sorted(set(known_zones) - recent_zones):
        anomalies.append(_anomaly("DEAD_ZONE", "WARN", f"No visitor activity in {zone} for 30 minutes.", "Verify zone merchandising and camera coverage."))
    return anomalies


def _anomaly(kind: str, severity: str, message: str, suggested_action: str) -> dict[str, str]:
    return {"type": kind, "severity": severity, "message": message, "suggested_action": suggested_action}
