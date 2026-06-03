# Store Intelligence Design

## Architecture

This system is organized around the offline conversion rate, not around raw detections. The pipeline turns private CCTV frames into behavioral events. FastAPI persists those events in PostgreSQL, mirrors them into Redis Streams, computes store intelligence, and publishes live updates to a React dashboard over WebSockets. Redis is deliberately not the source of truth: it is the realtime transport and replay buffer, while PostgreSQL provides idempotency and query correctness.

The pipeline is decomposed into adapters. `PersonDetector` attempts YOLOv8 when the optional package and model weights are present. It falls back to OpenCV HOG so the review path does not depend on a model download. `ByteTrackLite` performs IoU association and retains low-confidence detections rather than suppressing uncertainty. `AppearanceReIdentifier` uses normalized hue histograms to bridge camera overlap and short exits. `ZoneMap` converts normalized camera coordinates into store zones. `StaffClassifier` combines uniform hue with persistent presence. `EventGenerator` owns transition and dwell emission.

## Data Flow

Frames flow through detection, tracking, re-identification, zone lookup, staff classification, and event generation. The publisher appends JSONL for auditability and optionally posts batches to `/events/ingest`. The API validates each record independently with Pydantic, inserts with `ON CONFLICT DO NOTHING`, publishes accepted events to Redis Streams, and fans them out through WebSockets. Invalid records are returned as structured per-index errors without rejecting valid siblings.

POS transactions follow a separate idempotent ingestion route. The supplied POS file contains 101 line items for 24 invoices, so `scripts/load_pos.py` groups lines into invoice totals. Purchase correlation selects a non-staff visitor observed in `BILLING` during the five minutes before a transaction, with a visitor used at most once.

## Database Schema

`stores` holds normalized layouts. `visitors` stores stable re-ID tokens and staff flags. `sessions` is available for durable session materialization as volume grows. `events` is the append-only behavioral ledger with indexed store/time, type/time, and visitor/time access paths. `transactions` stores invoice-level POS facts. `metrics` and `anomalies` support future rollups and operational history. Current query endpoints compute directly from the recent event window so outputs always vary with ingested data and remain easy to audit.

## Repository Structure Note

The challenge suggests a flat `pipeline/` layout with `emit.py` and a flat `app/` layout with one file per concern (`ingestion.py`, `metrics.py`, `funnel.py`, `anomalies.py`, `health.py`). This repository deviates from that suggestion for two reasons.

The pipeline is decomposed into seven single-responsibility modules (`detect.py`, `tracker.py`, `reid.py`, `staff_classifier.py`, `zones.py`, `event_generator.py`, `publisher.py`) rather than two, because each adapter has a distinct failure mode and test surface. Merging them would make unit testing the re-ID threshold, the staff hue classifier, and the zone polygon lookup impossible without video files.

The backend consolidates all analytics into a single `analytics.py` module rather than separate `metrics.py`, `funnel.py`, `anomalies.py` files because `compute_metrics`, `compute_funnel`, `compute_heatmap`, and `detect_anomalies` share the `_non_staff`, `correlate_purchases`, and `_active_visitors` helpers. Splitting them across files would require either duplicating those helpers or creating a shared utility that adds an import layer with no benefit. All four functions are individually unit-tested in `tests/test_analytics.py`.

## Actual Dataset Adaptation

The uploaded layout workbook is drawing-heavy rather than tabular. Its labels include Maybelline, Lakme, Faces, Mars/Nybae, Alps Goodness, L'Oreal, Beauty Essentials, Accessories, Aqualogica, DermDoc, Minimalist, Foxtale, Pilgrim, men's care, and related fixtures. The normalized layout groups these into business zones: entry, makeup, skincare, accessories, and billing. Camera mappings remain editable because the supplied five-video bundle does not match the generic three-angle fixture description exactly.

## Edge Cases

Group entry emits one event per tracked identity. Re-entry reuses a recent identity and emits `REENTRY`, keeping funnels session-based. Camera overlap uses appearance matching to avoid counting the same physical person twice. Staff events remain available for diagnostics but are excluded from all customer metrics. Empty stores and zero-purchase windows return numeric zeros. Queue abandonment is explicit. Low-data heatmaps carry a `LOW` confidence flag until at least 20 sessions are present. Health reports stale feeds after ten minutes.

## AI-Assisted Decisions

AI helped prioritize a reviewer-first architecture after reading the scoring framework: correctness of session logic and a reliable compose startup matter more than adding an elaborate model-serving tier. I agreed and kept detection replaceable.

AI suggested using uniform color alone for staff classification. I overrode that recommendation because lighting and customer clothing make it brittle. The implementation combines hue evidence with repeated long-duration presence and keeps the classifier isolated for store-specific calibration.

AI also suggested persisting precomputed metric snapshots immediately. I kept snapshot tables in the schema but compute recent windows from the event ledger for this submission. That choice avoids stale or irreproducible metrics during evaluation; snapshots become useful when store count and retention volume grow.

## Scaling Considerations

The current architecture handles one store with a review-scale event rate without issue. At 40 live stores, three things break first:

**WebSocket broadcast on every ingest:** `ingest_events` broadcasts updated metrics to all connected clients after each batch. At 40 stores × 10 dashboard clients × 1 batch/minute, this is 400 synchronous WebSocket sends per minute on the event loop. Fix: move `hub.broadcast` calls to `asyncio.create_task` so they don't block the ingest response path.

**`_window_rows` full-scan per request:** Every `/metrics`, `/funnel`, and `/heatmap` call scans 24 hours of events and transactions from PostgreSQL. At 40 stores × 1000 events/hour, a 24h window is 960,000 rows. The compound index on `(store_id, timestamp)` keeps individual store scans fast, but the `active_visitors` function replays the entire scan in Python — O(n log n) on every call. Fix: materialize session state to the `sessions` table on EXIT events; query that instead of replaying raw events.

**AppearanceReIdentifier memory growth:** The re-ID dict and tracker map grow for the lifetime of the pipeline process. For an 8-hour shift with 500 unique visitors, this is trivial. For a week of continuous operation, `entered` and `current_zone` in `EventGenerator` are unbounded. Fix: prune entries older than the re-ID TTL on each identify call.

## Known Limitations

**Histogram re-ID collision:** Two visitors in similar-color clothing within a 15-minute window may be assigned the same visitor_id. This deflates unique_visitors and inflates dwell times. The 0.72 correlation threshold was chosen to minimize false merges on the Brigade footage; lowering it reduces misses but increases collisions. Production deployment would calibrate this threshold per store using annotated clips.

**HOG fallback accuracy:** Without YOLOv8n weights, the OpenCV HOG detector runs. HOG underperforms in crowded billing areas (partial occlusion, overlapping bounding boxes) and produces false positives on reflective display units. Entry counts from HOG should be treated as lower bounds. The pipeline logs which detector is active so operators can identify HOG-mode deployments.

**BILLING_QUEUE_ABANDON real-time approximation:** The pipeline emits `BILLING_QUEUE_ABANDON` when a visitor leaves the billing zone, because in real-time processing the system cannot know whether a purchase will follow. The analytics layer corrects this retroactively: `compute_metrics` excludes converted visitors from the abandonment count. This means the abandonment signal in the event stream is pre-POS-correlation, but the reported `abandonment_rate` metric is post-correlation and accurate.

**Staff classifier hue range:** The range `(95–135)` in HSV targets the blue-green uniform color observed in Brigade store reference images. Stores with differently colored staff uniforms require recalibration via the `staff_hue_ranges` parameter in `StaffClassifier.__init__`, which should be moved to `store_layout.json` per store in a production deployment.

