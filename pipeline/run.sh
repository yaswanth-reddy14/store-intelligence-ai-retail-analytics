#!/usr/bin/env bash
# Process all supplied CCTV clips and generate events.jsonl + pos_transactions.jsonl.
# Run from the repository root:
#   bash pipeline/run.sh
# Optional env vars:
#   API_URL      – POST events to a live API during processing (default: no posting)
#   STORE1_DIR   – path to Store 1 video folder  (default: cam_videos/Store 1)
#   STORE2_DIR   – path to Store 2 video folder  (default: cam_videos/Store 2)
#   POS_CSV      – path to POS CSV file           (default: data/pos.csv)
#   FRAME_STRIDE – sample every Nth frame         (default: 15, i.e. 1 fps from 15 fps)
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
cd "$ROOT_DIR"

STORE1_DIR="${STORE1_DIR:-cam_videos/Store 1}"
STORE2_DIR="${STORE2_DIR:-cam_videos/Store 2}"
POS_CSV="${POS_CSV:-data/pos.csv}"
FRAME_STRIDE="${FRAME_STRIDE:-15}"
STARTED_AT="2026-04-10T12:10:00+05:30"

# Clear previous output so two runs do not double-count visitors.
: > events.jsonl
: > pos_transactions.jsonl

# ── Store 1 → ST1008 ──────────────────────────────────────────────────────────
echo "=== Processing Store 1 (ST1008) ==="
python -m pipeline.run_pipeline \
    "$STORE1_DIR/CAM 3 - entry.mp4" \
    "$STORE1_DIR/CAM 1 - zone.mp4" \
    "$STORE1_DIR/CAM 2 - zone.mp4" \
    "$STORE1_DIR/CAM 5 - billing.mp4" \
    --store-id ST1008 \
    --started-at "$STARTED_AT" \
    --frame-stride "$FRAME_STRIDE" \
    --output events.jsonl \
    ${API_URL:+--api-url "$API_URL"}

# ── Store 2 → STORE_BLR_002 ───────────────────────────────────────────────────
echo "=== Processing Store 2 (STORE_BLR_002) ==="
python -m pipeline.run_pipeline \
    "$STORE2_DIR/entry 1.mp4" \
    "$STORE2_DIR/entry 2.mp4" \
    "$STORE2_DIR/zone.mp4" \
    "$STORE2_DIR/billing_area.mp4" \
    --store-id STORE_BLR_002 \
    --started-at "$STARTED_AT" \
    --frame-stride "$FRAME_STRIDE" \
    --output events.jsonl \
    ${API_URL:+--api-url "$API_URL"}

# ── POS transactions ──────────────────────────────────────────────────────────
echo "=== Generating POS transactions from $POS_CSV ==="
python scripts/load_pos.py "$POS_CSV" \
    --output-jsonl pos_transactions.jsonl \
    --no-rebase

EVENT_COUNT=$(wc -l < events.jsonl)
TXN_COUNT=$(wc -l < pos_transactions.jsonl)
echo ""
echo "Done."
echo "  events.jsonl          : $EVENT_COUNT events"
echo "  pos_transactions.jsonl: $TXN_COUNT transactions"
echo ""
echo "To ingest into a running API:"
echo "  python -c \""
echo "  import json, os, requests"
echo "  headers = {'X-Ingest-Key': os.environ['INGEST_API_KEY']}"
echo "  events = [json.loads(l) for l in open('events.jsonl')]"
echo "  requests.post('http://localhost:8000/events/ingest', json={'events': events}, headers=headers).raise_for_status()"
echo "  txns = [json.loads(l) for l in open('pos_transactions.jsonl')]"
echo "  requests.post('http://localhost:8000/transactions/ingest', json={'transactions': txns}, headers=headers).raise_for_status()"
echo "  \""
