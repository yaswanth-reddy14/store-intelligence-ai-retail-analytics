from __future__ import annotations

import argparse
import csv
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests


def normalize(path: str) -> list[dict]:
    """
    Group line-item POS rows into invoice-level transactions.

    Supports both:
      - challenge spec format: invoice_number, store_id, timestamp, basket_value_inr
      - Brigade export format: order_id, order_date, order_time, store_id,
                               product_id, brand_name, total_amount
    """
    invoices: dict[str, dict] = defaultdict(lambda: {"basket_value_inr": 0.0, "lines": 0})
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            # ── Determine the grouping key ──────────────────────────────────────
            if "invoice_number" in row:
                # Challenge spec format — group by invoice_number
                key = row["invoice_number"]
                ts_str = row["timestamp"]
                store_id = row["store_id"]
                amount = float(row.get("basket_value_inr") or 0)
            else:
                # Brigade export format — group by (store_id, order_date, order_time)
                store_id = row["store_id"]
                date_str = row["order_date"]   # "10-04-2026"
                time_str = row["order_time"]   # "12:15:05"
                key = f"{store_id}_{date_str}_{time_str}"
                ts_dt = datetime.strptime(
                    f"{date_str} {time_str}", "%d-%m-%Y %H:%M:%S"
                ).replace(tzinfo=ZoneInfo("Asia/Kolkata"))
                ts_str = ts_dt.isoformat()
                amount = float(row.get("total_amount") or row.get("basket_value_inr") or 0)

            invoice = invoices[key]
            invoice.update({
                "transaction_id": key.replace(" ", "_").replace(":", ""),
                "store_id": store_id,
                "timestamp": ts_str,
                "metadata": {},
            })
            invoice["basket_value_inr"] += amount
            invoice["lines"] += 1

    return [
        {**item, "basket_value_inr": round(item["basket_value_inr"], 2)}
        for item in invoices.values()
    ]


def rebase_to_now(transactions: list[dict]) -> list[dict]:
    """
    Shift all transaction timestamps so the earliest falls 20 minutes ago.
    Preserves relative inter-transaction spacing for POS-event correlation.
    """
    parsed = [datetime.fromisoformat(t["timestamp"]) for t in transactions]
    if not parsed:
        return transactions
    oldest = min(p.astimezone(timezone.utc) for p in parsed)
    target_start = datetime.now(timezone.utc) - timedelta(minutes=20)
    offset = target_start - oldest
    rebased = []
    for t, original_ts in zip(transactions, parsed):
        new_ts = original_ts.astimezone(timezone.utc) + offset
        rebased.append({**t, "timestamp": new_ts.isoformat().replace("+00:00", "Z")})
    return rebased


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Normalise invoice lines and ingest POS transactions.")
    parser.add_argument("csv_path", help="Path to POS CSV file")
    parser.add_argument("--api-url", default="http://localhost:8000", help="API base URL for ingestion")
    parser.add_argument("--output-jsonl", metavar="FILE",
                        help="Write transactions to JSONL file instead of (or in addition to) posting to API")
    parser.add_argument("--no-rebase", action="store_true",
                        help="Keep original timestamps (do not shift to current 24h window)")
    args = parser.parse_args()

    transactions = normalize(args.csv_path)
    if not args.no_rebase:
        transactions = rebase_to_now(transactions)

    if args.output_jsonl:
        out = Path(args.output_jsonl)
        out.write_text(
            "\n".join(json.dumps(t) for t in transactions) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote {len(transactions)} transactions to {out}")

    if args.api_url and not args.output_jsonl:
        response = requests.post(
            f"{args.api_url.rstrip('/')}/transactions/ingest",
            json={"transactions": transactions},
            headers={"X-Ingest-Key": os.environ["INGEST_API_KEY"]},
            timeout=30,
            allow_redirects=False,
        )
        response.raise_for_status()
        print(response.json())
