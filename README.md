# Purplle Store Intelligence

Production-minded store analytics from raw CCTV events, POS transactions, and store zones. The submission starts PostgreSQL, Redis, FastAPI, and a React dashboard with one command.

## Quick Start

```bash
git clone <submission-repository>
cd store-intelligence
docker compose up --build
python scripts/demo_events.py
python scripts/load_pos.py "C:\path\to\Brigade_Bangalore_10_April_26.csv"
```

Open:

- API docs: `http://localhost:8000/docs`
- Dashboard: `http://localhost:3000`
- Acceptance metric alias: `http://localhost:8000/metrics`
- Store metrics: `http://localhost:8000/stores/ST1008/metrics`

## Detection Pipeline

Install the lightweight offline dependencies and process the supplied private clips:

```bash
python -m pip install -r pipeline/requirements.txt
python -m pipeline.run_pipeline "C:\path\to\CAM 1.mp4" "C:\path\to\CAM 2.mp4" "C:\path\to\CAM 3.mp4" "C:\path\to\CAM 4.mp4" "C:\path\to\CAM 5.mp4" --api-url http://localhost:8000
```

The pipeline writes `events.jsonl` and ingests batches into the API. `ultralytics` is included in `pipeline/requirements.txt` and `yolov8n.pt` (~6 MB) auto-downloads from Ultralytics CDN on the first run if not already present. The tracking layer keeps low-confidence detections, links trajectories with IoU association, uses appearance histograms for overlap and re-entry handling, and emits the exact challenge schema.

## Actual Input Notes

The provided Brigade bundle differs from the generic PDF fixture description:

- Five clips were supplied, each 1080p and roughly 2.1 to 2.5 minutes.
- The layout workbook is an embedded floor-plan drawing plus labelled merchandising areas, not a JSON file.
- The POS export is a line-item retail report with 101 rows and 24 invoices for store `ST1008`, not the four-column example schema.
- `sample_events.jsonl`, `assertions.py`, and `store_layout.json` were not included in the uploaded bundle.

`config/store_layout.json` and `scripts/load_pos.py` normalize these real inputs into the challenge contract. Camera roles are configuration, not analytics assumptions.

## API

| Endpoint | Purpose |
| --- | --- |
| `POST /events/ingest` | Validates, deduplicates, and partially accepts batches up to 500 |
| `POST /transactions/ingest` | Idempotent POS transaction ingestion |
| `GET /stores/{id}/metrics` | Visitors, conversion, dwell, queue, abandonment, revenue |
| `GET /stores/{id}/funnel` | Session-based Entry -> Zone Visit -> Billing Queue -> Purchase |
| `GET /stores/{id}/heatmap` | Zone visits, dwell, normalized score, confidence |
| `GET /stores/{id}/anomalies` | Queue spike and dead-zone anomaly feed |
| `GET /health` | API, PostgreSQL, Redis, feed freshness |
| `GET /ws` | WebSocket live event channel |

## Tests

```bash
python -m pip install pytest pydantic numpy opencv-python-headless pytest-cov
pytest -q
pytest --cov=backend/app --cov=pipeline --cov-report=term-missing
```

Tests cover: empty stores, all-staff traffic, re-entry deduplication, group entry (3 simultaneous), camera overlap re-ID, zero purchases, POS time-window correlation, billing abandonment exclusion for converted visitors, heatmap confidence, queue spikes, dead zones, schema rejection, UUID uniqueness, and API idempotency (duplicate ingest, duplicate transaction).

**Coverage: 84%** (analytics 98%, main 88%, pipeline components 89–100%). The uncovered lines are the video-capture loop in `run_pipeline.py` (requires actual CCTV clips) and WebSocket disconnect handling (requires live clients).

### Detection Model

YOLOv8n is the primary detector. `ultralytics` is a pinned dependency in `pipeline/requirements.txt`. On the first run the 6 MB nano weights download automatically from Ultralytics CDN — no manual step required. If `ultralytics` cannot be imported (air-gapped machine), the pipeline logs a warning and falls back to OpenCV HOG; HOG entry counts are lower bounds and not suitable for production metrics.

