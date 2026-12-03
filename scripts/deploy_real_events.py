"""
Post CCTV-derived events and POS transactions directly to a running API.

Usage:
    python scripts/deploy_real_events.py
    python scripts/deploy_real_events.py --api-url https://store-intelligence-api-3fkg.onrender.com

This script rebases all event and transaction timestamps to the current time window
(same logic as the server-side _seed_events/_seed_transactions functions) so every
event lands inside the 24-hour analytics window.

Use this to populate the deployed API database with real data without touching the
database directly.  The CCTV videos stay local — only the derived events are sent.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests


def rebase_events(events: list[dict]) -> tuple[list[dict], timedelta]:
    """Shift event timestamps so the first event is at 'now'."""
    anchor = min(
        datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00"))
        for e in events
    )
    offset = datetime.now(timezone.utc) - anchor
    rebased = []
    for e in events:
        orig = datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")).astimezone(timezone.utc)
        rebased.append({**e, "timestamp": (orig + offset).isoformat().replace("+00:00", "Z")})
    return rebased, offset


def rebase_transactions(txns: list[dict], offset: timedelta) -> list[dict]:
    """Apply the same offset as events to preserve POS-billing correlation."""
    rebased = []
    for t in txns:
        orig = datetime.fromisoformat(t["timestamp"]).astimezone(timezone.utc)
        rebased.append({**t, "timestamp": (orig + offset).isoformat().replace("+00:00", "Z")})
    return rebased


def post_batch(api_url: str, endpoint: str, key: str, items: list[dict], batch_size: int = 500) -> None:
    for i in range(0, len(items), batch_size):
        batch = items[i: i + batch_size]
        r = requests.post(
            f"{api_url.rstrip('/')}/{endpoint}",
            json={key: batch},
            headers={"X-Ingest-Key": os.environ["INGEST_API_KEY"]},
            timeout=60,
            allow_redirects=False,
        )
        r.raise_for_status()
        result = r.json()
        accepted = result.get("accepted", len(batch))
        print(f"  {endpoint} [{i}–{i+len(batch)}]: accepted={accepted} duplicates={result.get('duplicates',0)} rejected={result.get('rejected',0)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest real CCTV events into the deployed API.")
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--events-file", default="events.jsonl")
    parser.add_argument("--pos-file", default="pos_transactions.jsonl")
    args = parser.parse_args()

    events_path = Path(args.events_file)
    pos_path = Path(args.pos_file)

    if not events_path.exists():
        raise SystemExit(f"events file not found: {events_path}")
    if not pos_path.exists():
        raise SystemExit(f"POS file not found: {pos_path}")

    events = [json.loads(l) for l in events_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    txns   = [json.loads(l) for l in pos_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    if not events:
        raise SystemExit("events.jsonl is empty — run pipeline/run.sh first")

    print(f"Rebasing {len(events)} events and {len(txns)} transactions to current time window …")
    rebased_events, offset = rebase_events(events)
    rebased_txns = rebase_transactions(txns, offset)

    print(f"Posting to {args.api_url} …")
    post_batch(args.api_url, "events/ingest", "events", rebased_events)
    post_batch(args.api_url, "transactions/ingest", "transactions", rebased_txns)

    print()
    print("Done. Dashboard will reflect real CCTV-derived analytics immediately via WebSocket push.")
    print(f"  Events  : {len(events)} (from actual video footage)")
    print(f"  Stores  : {sorted(set(e['store_id'] for e in events))}")
    print(f"  Revenue : INR {sum(t['basket_value_inr'] for t in txns):,.2f}")
