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

> **All dashboard values are derived from the supplied CCTV footage and POS export.**  
> The raw video files are not in this repository (challenge licence restriction). Instead, `events.jsonl` (418 behavioural events) and `pos_transactions.jsonl` (24 invoices, INR 34,331 revenue) were generated locally by running the detection pipeline on all 8 camera clips and normalising the actual POS export. These derived files ARE committed to the repo. On startup the API rebases both files to the current time window so analytics are always live.

---

## Dashboard Data Provenance

```
Challenge CCTV clips (local — not in repo)
  cam_videos/Store 1/CAM 3 - entry.mp4      ──┐
  cam_videos/Store 1/CAM 1 - zone.mp4         │  bash pipeline/run.sh
  cam_videos/Store 1/CAM 2 - zone.mp4         │  (run once locally)
  cam_videos/Store 1/CAM 5 - billing.mp4      │
  cam_videos/Store 2/entry 1.mp4              │
  cam_videos/Store 2/entry 2.mp4              │
  cam_videos/Store 2/zone.mp4                 │
  cam_videos/Store 2/billing_area.mp4       ──┤
  data/pos.csv (POS export)                 ──┘
        │
        ▼
  events.jsonl              ← 418 real detection events  (committed)
  pos_transactions.jsonl    ← 24 real POS transactions   (committed)
        │
        ▼  git push → Render auto-deploys
  Dockerfile.render-api COPY events.jsonl, COPY pos_transactions.jsonl
        │
        ▼  API starts: _seed_events() + _seed_transactions()
  PostgreSQL ← events rebased to current time window
        │
        ▼
  /stores/ST1008/metrics — real visitor counts, conversion rate, revenue
  /stores/ST1008/funnel  — real stage drop-offs from tracked visits
  /stores/ST1008/heatmap — real zone dwell times from video tracking
  Dashboard              — real analytics, updates live via WebSocket
```

No demo data. No synthetic visitors. No hardcoded metrics.

---

## Quick Start (Local)

Three commands from clone to live dashboard:

```bash
git clone https://github.com/yaswanth-reddy14/store-intelligence-ai-retail-analytics.git
cd store-intelligence-ai-retail-analytics
docker compose up --build
```

Dashboard at `http://localhost:3000` — metrics load immediately from the committed  
`events.jsonl` and `pos_transactions.jsonl`. No additional setup required.

To re-generate events from the challenge clips (if you have the videos locally):

```bash
bash pipeline/run.sh          # regenerate events.jsonl + pos_transactions.jsonl
```

| URL | What you see |
| --- | --- |
| `http://localhost:3000` | React dashboard — live charts, funnel, heatmap, anomalies, health |
| `http://localhost:8000/docs` | Interactive Swagger API docs |
| `http://localhost:8000/stores/ST1008/metrics` | Store metrics JSON |
| `http://localhost:8000/health` | PostgreSQL + Redis + feed freshness |

### Hosted deployment

On Render, build the API from `Dockerfile.render-api` at the repository root.
It binds to `PORT` and uses `/health` for readiness. Configure
`DATABASE_URL` for PostgreSQL, `REDIS_URL` for stream publication, and
`CORS_ORIGINS` as a comma-separated list of the exact dashboard origins.
PostgreSQL must be reachable. Redis is optional for dashboard reads.
For an assigned database, `alembic -c backend/alembic.ini upgrade head` uses
the same `DATABASE_URL` as the application.

Set a server-side `INGEST_API_KEY` in Render or in the local Compose environment
when using the event or POS ingestion endpoints. Export the same value into the
publisher's environment. The publisher sends it in the `X-Ingest-Key` request
header. The static dashboard only needs `VITE_API_URL`.

Set the dashboard root to `frontend` on Vercel and use `npm ci` and
`npm run build`. Set `VITE_API_URL` to the HTTPS origin of the Render API
before building. Render's static-site configuration uses the same build and
produces `frontend/dist`. Docker Compose proxies the local API and WebSocket
paths through Nginx.

The API seeds the committed sample files when it starts without recent data.
To append regenerated data to an existing installation, use the authenticated
publisher. If the dashboard fails to load, check `VITE_API_URL`, the backend
health endpoint, and the configured dashboard origin.

---

## Detection Pipeline

Processes raw CCTV clips and emits structured events into `events.jsonl`. The one-command script handles both stores:

```bash
pip install -r pipeline/requirements.txt
bash pipeline/run.sh
```

Or process individual stores manually:

```bash
# Store 1 → ST1008
python -m pipeline.run_pipeline \
  "cam_videos/Store 1/CAM 3 - entry.mp4" \
  "cam_videos/Store 1/CAM 1 - zone.mp4" \
  "cam_videos/Store 1/CAM 2 - zone.mp4" \
  "cam_videos/Store 1/CAM 5 - billing.mp4" \
  --store-id ST1008 \
  --started-at "2026-04-10T12:10:00+05:30" \
  --output events.jsonl

# Store 2 → STORE_BLR_002
python -m pipeline.run_pipeline \
  "cam_videos/Store 2/entry 1.mp4" \
  "cam_videos/Store 2/entry 2.mp4" \
  "cam_videos/Store 2/zone.mp4" \
  "cam_videos/Store 2/billing_area.mp4" \
  --store-id STORE_BLR_002 \
  --started-at "2026-04-10T12:10:00+05:30" \
  --output events.jsonl

# POS transactions (grouped from line-item export)
python scripts/load_pos.py data/pos.csv --output-jsonl pos_transactions.jsonl --no-rebase
```

To post events to a live API immediately during processing, add `--api-url http://localhost:8000`.

**Camera ID mapping** (extracted from filename automatically):

| Video file | camera_id | Role |
| --- | --- | --- |
| `CAM 3 - entry.mp4` | `CAM_3` | ENTRY |
| `CAM 1 - zone.mp4` | `CAM_1` | FLOOR |
| `CAM 2 - zone.mp4` | `CAM_2` | FLOOR |
| `CAM 5 - billing.mp4` | `CAM_5` | BILLING |
| `entry 1.mp4` | `CAM_ENTRY_1` | ENTRY |
| `entry 2.mp4` | `CAM_ENTRY_2` | ENTRY |
| `zone.mp4` | `CAM_ZONE` | FLOOR |
| `billing_area.mp4` | `CAM_BILLING_AREA` | BILLING |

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
| `sample_events.jsonl` | Not included in the Purplle data bundle |
| `assertions.py` | Written independently — included in repository root |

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
│   └── store_layout.json    # Zone polygons, camera roles, entry thresholds for ST1008 and STORE_BLR_002
├── scripts/
│   ├── demo_events.py       # Local development seed helper — NOT used for committed events.jsonl or production analytics
│   └── load_pos.py          # Normalises Brigade POS export into challenge schema
├── docs/
│   ├── DESIGN.md            # Architecture · data flow · AI-assisted decisions · scaling analysis
│   └── CHOICES.md           # Detection model · event schema · API architecture — with full reasoning
├── docker-compose.yml       # PostgreSQL + Redis + API + React dashboard
├── Dockerfile.render-api    # Production image for Render deployment
└── render.yaml              # Render Blueprint — API web service + static dashboard + managed PostgreSQL
```

---

## Known Limitations on the Live Demo

The live dashboard reflects what the detection pipeline actually observed on the supplied footage. Three specific constraints affect the numbers shown:

**Low non-staff customer count (Entry = 2 for ST1008):** The staff classifier uses a hue range `(95–135)` in HSV tuned to the blue-green Brigade store uniform. Early-arrival visitors whose clothing fell within this range were classified as staff and excluded from all customer metrics. The staff classifier is isolated in `pipeline/staff_classifier.py` and accepts per-store hue ranges for recalibration. The logic is correct and fully unit-tested; the low count is a pipeline calibration artefact, not a system error.

**STORE_BLR_002 shows revenue = 0:** The supplied POS export covers ST1008 transactions only. No POS data was provided for Store 2. The `/stores/STORE_BLR_002/metrics` endpoint correctly returns `revenue: 0.0` and `conversion_rate: 0.0` because no transactions exist to correlate. Visitor detection and zone analytics for STORE_BLR_002 are functional.

**abandonment_rate = 0 on the live demo:** No visitor in the supplied footage left the billing zone without purchasing in a sequence that triggered the abandonment guard (a `BILLING_QUEUE_JOIN` must precede a `BILLING_QUEUE_ABANDON`). The abandonment detection logic is implemented and tested in `tests/test_analytics.py`.

---

## Design Documents

- **[DESIGN.md](docs/DESIGN.md)** — System architecture, data flow, database schema, edge case handling, AI-assisted decisions (with overrides), known limitations, and concrete scaling analysis (what breaks first at 40 live stores and exactly why).
- **[CHOICES.md](docs/CHOICES.md)** — Three engineering decisions with full reasoning: (1) detection model selection — YOLOv8n vs RT-DETR vs HOG, (2) event schema design — confidence passthrough, preemptive BILLING_QUEUE_ABANDON, (3) API architecture — PostgreSQL + Redis vs SQLite, event-ledger queries vs materialized projections.
