from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import datetime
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Normalize invoice lines and ingest POS transactions.")
    parser.add_argument("csv_path")
    parser.add_argument("--api-url", default="http://localhost:8000")
    args = parser.parse_args()
    transactions = normalize(args.csv_path)
    response = requests.post(f"{args.api_url}/transactions/ingest", json={"transactions": transactions}, timeout=30)
    response.raise_for_status()
    print(response.json())

