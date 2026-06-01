from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests


def normalize(path: str) -> list[dict]:
    invoices: dict[str, dict] = defaultdict(lambda: {"basket_value_inr": 0.0, "lines": 0})
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            invoice = invoices[row["invoice_number"]]
            invoice.update({
                "transaction_id": row["invoice_number"],
                "store_id": row["store_id"],
                "timestamp": datetime.strptime(f"{row['order_date']} {row['order_time']}", "%d-%m-%Y %H:%M:%S").replace(tzinfo=ZoneInfo("Asia/Kolkata")).isoformat(),
                "metadata": {"order_id": row["order_id"], "source": "Brigade POS export"},
            })
            invoice["basket_value_inr"] += float(row["total_amount"] or 0)
            invoice["lines"] += 1
    return [{**item, "basket_value_inr": round(item["basket_value_inr"], 2)} for item in invoices.values()]


def rebase_to_now(transactions: list[dict]) -> list[dict]:
    """Shift all transaction timestamps so the earliest falls 20 minutes ago.

    The Brigade POS export has historical dates (e.g. April 2026). The API's
    24-hour query window would exclude them entirely, making conversion_rate
    always 0. Rebasing preserves the relative inter-transaction spacing while
    placing them inside the current window so POS correlation works correctly.
    """
    parsed = [
        datetime.fromisoformat(t["timestamp"])
        for t in transactions
    ]
    if not parsed:
        return transactions
    oldest = min(parsed)
    target_start = datetime.now(timezone.utc) - timedelta(minutes=20)
    offset = target_start - oldest.astimezone(timezone.utc)
    rebased = []
    for t, original_ts in zip(transactions, parsed):
        new_ts = original_ts.astimezone(timezone.utc) + offset
        rebased.append({**t, "timestamp": new_ts.isoformat().replace("+00:00", "Z")})
    return rebased


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Normalize invoice lines and ingest POS transactions.")
    parser.add_argument("csv_path")
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--no-rebase", action="store_true", help="Ingest with original timestamps (disables 24h window rebasing)")
    args = parser.parse_args()
    transactions = normalize(args.csv_path)
    if not args.no_rebase:
        transactions = rebase_to_now(transactions)
    response = requests.post(f"{args.api_url}/transactions/ingest", json={"transactions": transactions}, timeout=30)
    response.raise_for_status()
    print(response.json())

