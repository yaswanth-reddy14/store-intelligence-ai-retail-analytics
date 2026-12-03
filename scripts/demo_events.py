from __future__ import annotations

import argparse
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import requests


def event(visitor: str, kind: str, timestamp: datetime, store_id: str, zone: str | None = None, dwell: int = 0, queue_depth: int | None = None, staff: bool = False) -> dict:
    metadata = {"session_seq": 1}
    if queue_depth is not None:
        metadata["queue_depth"] = queue_depth
    return {
        "event_id": str(uuid4()), "store_id": store_id, "camera_id": "CAM_4" if zone == "BILLING" else "CAM_1",
        "visitor_id": visitor, "event_type": kind, "timestamp": timestamp.isoformat().replace("+00:00", "Z"),
        "zone_id": zone, "dwell_ms": dwell, "is_staff": staff, "confidence": 0.93, "metadata": metadata,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--store-id", default="ST1008")
    args = parser.parse_args()
    store_id = args.store_id
    now = datetime.now(timezone.utc)
    events = []
    for index in range(1, 13):
        visitor, seen = f"VIS_DEMO_{index:03d}", now - timedelta(minutes=12 - index)
        events += [
            event(visitor, "ENTRY", seen, store_id),
            event(visitor, "ZONE_ENTER", seen + timedelta(seconds=20), store_id, "SKINCARE"),
            event(visitor, "ZONE_DWELL", seen + timedelta(seconds=55), store_id, "SKINCARE", 35000),
        ]
        if index <= 7:
            events.append(event(visitor, "BILLING_QUEUE_JOIN", seen + timedelta(minutes=2), store_id, "BILLING", queue_depth=index))
        if index in {6, 7}:
            events.append(event(visitor, "BILLING_QUEUE_ABANDON", seen + timedelta(minutes=4), store_id, "BILLING"))
        if index <= 4:
            events.append(event(visitor, "EXIT", seen + timedelta(minutes=5), store_id))
    headers = {"X-Ingest-Key": os.environ["INGEST_API_KEY"]}
    response = requests.post(f"{args.api_url}/events/ingest", json={"events": events}, headers=headers, timeout=30, allow_redirects=False)
    response.raise_for_status()
    print({"events": response.json()})
    # Use uuid4 for transaction IDs so re-running always injects fresh transactions with current timestamps
    transactions = [
        {
            "transaction_id": str(uuid4()),
            "store_id": store_id,
            "timestamp": (now - timedelta(minutes=10 - index)).isoformat().replace("+00:00", "Z"),
            "basket_value_inr": 450 + index * 125,
            "metadata": {"source": "demo replay"},
        }
        for index in range(1, 6)
    ]
    response = requests.post(f"{args.api_url}/transactions/ingest", json={"transactions": transactions}, headers=headers, timeout=30, allow_redirects=False)
    response.raise_for_status()
    print({"transactions": response.json()})
