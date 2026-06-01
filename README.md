# Purplle Store Intelligence

End-to-end store analytics pipeline: raw CCTV footage → structured behavioural events → real-time intelligence API → live dashboard. Covers the full challenge brief — detection, tracking, re-ID, zone intelligence, POS correlation, anomaly detection, and a React dashboard with WebSocket push.

---

## Live Demo

| Service | URL |
| --- | --- |
| **Dashboard** | https://store-intelligence-gamma.vercel.app |
| **API** | https://store-intelligence-api-3fkg.onrender.com |
| **Interactive Docs** | https://store-intelligence-api-3fkg.onrender.com/docs |
| **Health Check** | https://store-intelligence-api-3fkg.onrender.com/health |
| **Store Metrics** | https://store-intelligence-api-3fkg.onrender.com/stores/ST1008/metrics |
| **Funnel** | https://store-intelligence-api-3fkg.onrender.com/stores/ST1008/funnel |
| **Heatmap** | https://store-intelligence-api-3fkg.onrender.com/stores/ST1008/heatmap |
| **Anomalies** | https://store-intelligence-api-3fkg.onrender.com/stores/ST1008/anomalies |

> Free-tier cold start: first request after 15 min idle takes up to 30 s. Subsequent requests are fast.

> To see live metrics on the deployed dashboard, run `python scripts/demo_events.py --api-url https://store-intelligence-api-3fkg.onrender.com --store-id ST1008` to inject fresh demo data. Metrics update immediately via WebSocket push.

---

## Quick Start (Local)

Five commands from clone to live dashboard:

```bash
git clone https://github.com/yaswanth-reddy14/store-intelligence
cd store-intelligence
docker compose up --build
python scripts/demo_events.py --api-url http://localhost:8000
python scripts/load_pos.py "C:\path\to\Brigade_Bangalore_10_April_26.csv" --api-url http://localhost:8000
```

| URL | What you see |
| --- | --- |
| `http://localhost:3000` | React dashboard — live charts, funnel, heatmap, anomalies, health |
| `http://localhost:8000/docs` | Interactive Swagger API docs |
| `http://localhost:8000/stores/ST1008/metrics` | Store metrics JSON |
| `http://localhost:8000/health` | PostgreSQL + Redis + feed freshness |

---

## Detection Pipeline

Processes raw CCTV clips and ingests structured events into the API.

```bash
pip install -r pipeline/requirements.txt

python -m pipeline.run_pipeline \
  "C:\path\to\CAM 1.mp4" \
  "C:\path\to\CAM 2.mp4" \
  "C:\path\to\CAM 3.mp4" \
  "C:\path\to\CAM 4.mp4" \
  "C:\path\to\CAM 5.mp4" \
  --api-url http://localhost:8000
```

To feed into the live deployed API:

```bash
python -m pipeline.run_pipeline "C:\path\to\CAM 1.mp4" ... \
  --api-url https://store-intelligence-api-3fkg.onrender.com
```

**Pipeline stages:**

| Stage | Implementation |
| --- | --- |
| Detection | YOLOv8n — `yolov8n.pt` (~6 MB) auto-downloads on first run. Falls back to OpenCV HOG with a logged warning if `ultralytics` is unavailable. |
| Tracking | ByteTrack-inspired IoU association · `max_missed=20` handles 20-second occlusions · frame stride 15 (1 fps from 15 fps footage) |
| Re-ID | Normalized hue histogram correlation · 15-minute TTL · prevents cross-camera double-counting |
| Staff detection | Uniform hue range + long-presence fallback · sticky: once confirmed staff, always staff in that session |
| Zone mapping | Polygon-based from `config/store_layout.json` · threshold crossing direction for entry/exit |
| Output | `events.jsonl` audit log + live batch ingestion to `/events/ingest` |

---

## Dataset Notes

The supplied Brigade bundle differs from the generic fixture description in the brief:

| Brief describes | Actual dataset |
| --- | --- |
| 20-minute clips per camera angle | 5 clips · 1080p · 2.1–2.5 min each |
| `store_layout.json` (tabular JSON) | Excel workbook with floor-plan drawing and zone labels |
| `pos_transactions.csv` (4-column) | Line-item retail report · 101 rows · 24 invoices |
| `sample_events.jsonl`, `assertions.py` | Not included in the bundle |

`config/store_layout.json` normalises the floor-plan into the challenge contract format. `scripts/load_pos.py` groups line items into invoice-level totals. Camera roles are configuration, not hard-coded assumptions.

---

## API Reference

| Endpoint | Method | Description |
| --- | --- | --- |
| `/events/ingest` | POST | Validates, deduplicates by `event_id`, partially accepts batches ≤ 500. Structured per-index errors. |
| `/transactions/ingest` | POST | Idempotent POS ingestion |
| `/stores/{id}/metrics` | GET | Unique visitors, active visitors, conversion rate, avg dwell per zone, queue depth, abandonment rate, revenue |
| `/stores/{id}/funnel` | GET | Session-based Entry → Zone Visit → Billing Queue → Purchase with drop-off % |
| `/stores/{id}/heatmap` | GET | Zone visit frequency + avg dwell, normalised 0–100, per-zone `data_confidence` flag |
| `/stores/{id}/anomalies` | GET | Queue spike · conversion drop vs 7-day baseline · dead zone — each with `severity` and `suggested_action` |
| `/health` | GET | PostgreSQL + Redis status · per-store `last_event_timestamp` · `STALE_FEED` warning if > 10 min lag |
| `/metrics` | GET | Alias for `/stores/ST1008/metrics` (acceptance gate shortcut) |
| `/ws` | WebSocket | Live event and metrics push channel |

Ingest is idempotent: duplicate `event_id` values are silently skipped; valid siblings in the same batch are accepted; malformed events return structured per-index errors without rejecting the batch.

---

## Tests

```bash
pip install pytest pytest-cov pydantic numpy opencv-python-headless ultralytics
pytest -q
pytest --cov=backend/app --cov=pipeline --cov-report=term-missing
```

**26 tests · 84% coverage**

| Module | Stmts | Cover |
| --- | --- | --- |
| `analytics.py` | 115 | 98% |
| `schemas.py` | 56 | 98% |
| `db.py` | 88 | 93% |
| `staff_classifier.py` | 25 | 96% |
| `event_generator.py` | 47 | 91% |
| `zones.py` | 34 | 91% |
| `reid.py` | 38 | 89% |
| `main.py` | 188 | 88% |
| `tracker.py` | 46 | 100% |
| `session_manager.py` | 27 | 100% |
| `detect.py` / `publisher.py` | — | 59–62% (video-loop and API-call branches require live inputs) |
| `run_pipeline.py` | 52 | 0% (requires actual CCTV clips) |

**Edge cases covered:**

- Empty store — all metrics return zero safely
- All-staff clip — customer metrics are zero; staff events excluded throughout
- Re-entry deduplication — same visitor counted once across ENTRY + REENTRY in funnel
- Re-entry after EXIT — `entered` set cleared on EXIT; REENTRY fires correctly on next crossing
- Group entry (3 simultaneous) — 3 ENTRY events emitted, not 1
- Camera overlap re-ID — same person on two cameras gets one `visitor_id`
- Zero purchases — conversion rate is `0.0`, not null or error
- POS time-window correlation — 5-minute billing zone window
- Billing abandonment exclusion — converted visitors not counted as abandons
- Heatmap confidence flag — `LOW` until 20+ sessions
- Funnel monotonicity — Zone Visit cannot exceed Entry count
- Staff flicker — once classified staff, classification is sticky across frames
- Queue spike and dead-zone anomaly detection
- Schema validation — missing `zone_id`, naive timestamp both rejected
- API idempotency — duplicate ingest and duplicate transaction both handled

---

## Repository Structure

```
store-intelligence/
├── pipeline/
│   ├── detect.py            # YOLOv8n detector with HOG fallback
│   ├── tracker.py           # ByteTrack-inspired IoU tracker
│   ├── reid.py              # Appearance histogram re-identification
│   ├── staff_classifier.py  # Hue + presence staff detection (sticky)
│   ├── zones.py             # Polygon zone lookup and threshold crossing
│   ├── session_manager.py   # Per-visitor session state
│   ├── event_generator.py   # Transition → event emission
│   ├── publisher.py         # JSONL write + API batch ingestion
│   ├── run_pipeline.py      # Entry point — processes video clips
│   └── requirements.txt
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI routes, observability middleware, WebSocket hub
│   │   ├── analytics.py     # metrics, funnel, heatmap, anomaly computation
│   │   ├── schemas.py       # Pydantic event and transaction schemas
│   │   └── db.py            # SQLAlchemy models, init_db with retry
│   └── Dockerfile
├── frontend/
│   └── src/main.tsx         # React dashboard — Overview, Live Events, Funnel, Heatmap, Anomalies, Health
├── tests/
│   ├── test_analytics.py    # Session logic, metrics, funnel, anomalies, monotonicity
│   ├── test_api.py          # API acceptance surface — idempotency, partial success
│   ├── test_pipeline.py     # Re-ID, group entry, staff flicker, re-entry after EXIT
│   ├── test_pipeline_components.py  # Tracker, zone lookup, publisher
│   └── test_schemas.py      # Pydantic schema validation
├── config/
│   └── store_layout.json    # Zone polygons, camera roles, entry thresholds for ST1008
├── scripts/
│   ├── demo_events.py       # Seeds 49 realistic events + 5 POS transactions
│   └── load_pos.py          # Normalises Brigade POS export into challenge schema
├── docs/
│   ├── DESIGN.md            # Architecture · data flow · AI-assisted decisions · scaling analysis
│   └── CHOICES.md           # Detection model · event schema · API architecture — with full reasoning
├── docker-compose.yml       # PostgreSQL + Redis + API + React dashboard
├── Dockerfile.render-api    # Production image for Render deployment
└── render.yaml              # Render Blueprint — API web service + static dashboard + managed PostgreSQL
```

---

## Design Documents

- **[DESIGN.md](docs/DESIGN.md)** — System architecture, data flow, database schema, edge case handling, AI-assisted decisions (with overrides), known limitations, and concrete scaling analysis (what breaks first at 40 live stores and exactly why).
- **[CHOICES.md](docs/CHOICES.md)** — Three engineering decisions with full reasoning: (1) detection model selection — YOLOv8n vs RT-DETR vs HOG, (2) event schema design — confidence passthrough, preemptive BILLING_QUEUE_ABANDON, (3) API architecture — PostgreSQL + Redis vs SQLite, event-ledger queries vs materialized projections.
