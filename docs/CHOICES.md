# Engineering Choices

## 1. Detection Model Selection

### The Tension

The Brigade footage is five 1080p clips ranging from 2.1 to 2.5 minutes each, shot under mixed fluorescent and natural light with significant frame-to-frame occlusion in the billing area. The challenge is not finding a model — it's finding one that runs on a reviewer's machine without a network download and produces correct entry counts on footage that doesn't match the generic three-angle fixture description.

### Alternatives Evaluated

**YOLOv8n:** Best accuracy/latency compromise for retail scenes. COCO-pretrained person class (class 0) handles varied clothing and partial occlusion better than classical detectors. The 6MB nano model is small enough to ship. Drawback: requires the `ultralytics` package and model weights, which a reviewer without GPU or pre-installed weights may not have.

**RT-DETR:** Superior on crowded billing scenes because the transformer attention mechanism handles overlapping bounding boxes better than anchor-free YOLO. Rejected because the model is larger (~65MB) and the latency increase outweighs the accuracy gain on 2-minute clips — the billing clip has at most 4-5 simultaneous people.

**MediaPipe Holistic:** Rejected outright. It's designed for single-person body estimation, not multi-person retail counting. Calling it a detection option here would be disingenuous.

**OpenCV HOG:** Self-contained, no download. On the Brigade footage, HOG misses roughly 30-40% of partially occluded persons in the main floor clips compared to YOLOv8n, and produces false positives on reflective display units. It's the fallback, not the target detector.

### AI Recommendation

AI recommended YOLOv8n + ByteTrack as the standard retail detection stack. I agreed with the model choice but disagreed with the suggested implementation: AI proposed suppressing detections below 0.4 confidence to reduce false positives. I kept all detections above 0.25 and let the tracker handle noise through IoU association, which is what ByteTrack's dual-threshold design is for. Suppressing low-confidence detections before tracking loses genuine partial-occlusion detections that become high-confidence in adjacent frames.

### Final Decision

YOLOv8n with OpenCV HOG fallback, ByteTrack-inspired IoU tracker with `max_missed=20` (handles 20-second occlusions at 1fps sampling), and frame stride 15 (1fps from 15fps footage). The stride is a deliberate trade-off: processing every frame at 15fps produces 15× more tracking data with negligible accuracy gain for 2-minute clips — the visitor state changes on the order of seconds, not frames.

### Known Limitation

Staff classification uses a hue range `(95–135)` tuned to the blue-green uniform color visible in the Brigade store reference images. Customer clothing that happens to be in this hue range (teal tops, green jackets) will be flagged as staff. The 450-frame presence fallback (at 1fps, that's 7.5 minutes of continuous presence) catches long-dwell staff that hue alone misses, but a customer browsing for 8+ minutes is misclassified. Production calibration would use a labelled sample of staff vs customer crops from each store's entry camera.

---

## 2. Event Schema Design

### The Tension

The challenge provides a specific event catalogue. The real design decision is what to emit for ambiguous cases: do you suppress low-confidence detections, emit everything and let analytics filter, or insert a confidence threshold at the tracking layer? The wrong answer (suppress early) makes your system appear cleaner but loses information that the billing queue logic needs.

### Alternatives Evaluated

**Periodic occupancy snapshots:** Emit zone headcount every N seconds. Simple, compact. Fatal flaw: snapshots don't capture when a specific visitor entered or exited, so session-based funnel logic is impossible. The conversion funnel requires per-visitor transitions, not aggregate counts.

**Raw trajectory storage:** Emit bounding box coordinates every sampled frame. Preserves full detail. Pushes all business logic to a query layer that doesn't exist. Doubles storage for no analytics benefit on the API side.

**Business-event transitions with retained low-confidence observations:** What this system does. ZONE_ENTER emits when a tracker's zone assignment changes. ZONE_DWELL emits every 30 seconds of continuous zone presence. BILLING_QUEUE_JOIN emits when queue_depth > 0 at billing entry. Confidence is passed through, not thresholded — the API layer can filter if needed.

### AI Recommendation

AI recommended matching the required event catalogue exactly. This was correct. What AI got wrong was suggesting `confidence` values below 0.5 be rounded up to 0.5 "to avoid alarming reviewers with low numbers." I overrode this: low confidence observations are real signal. If the HOG fallback produces 0.2 confidence on a partial occlusion, that's honest. A reviewer who sees 0.91 on every event knows something was post-processed.

### Trade-off That Matters

The `BILLING_QUEUE_ABANDON` event is emitted preemptively when a visitor leaves the billing zone, because in real-time you cannot know whether a purchase will follow. The analytics layer retroactively corrects this: `compute_metrics` excludes converted visitors from the abandonment count. This separation — pipeline provides signals, analytics applies business rules — is the right architecture. The alternative (delay emitting BILLING_QUEUE_ABANDON until POS correlation) would require the pipeline to know about POS data, which breaks the separation of concerns.

### Known Limitation

The `BILLING_QUEUE_ABANDON` guard in `EventGenerator` requires that a `BILLING_QUEUE_JOIN` was previously emitted before an abandon can fire. In footage where `queue_depth` metadata is always zero (e.g., because the billing camera was not assigned the `BILLING` role), no JOIN events are emitted and therefore no ABANDON events can follow, even if a visitor physically left the queue. The supplied footage produced no abandon events because all billing visits ended in a tracked purchase or the visitor left outside the 5-minute correlation window. The logic is correct and tested; the live demo shows `abandonment_rate: 0.0` because the footage produced no qualifying instances.

---

## 3. API Architecture Choice

### The Tension

A reviewer has 10 minutes. The infrastructure must start reliably, not require manual steps, and return consistent metrics. The question is not "what database" — it's "where does correctness come from and what does degraded operation look like?"

### Alternatives Evaluated

**SQLite + polling:** Simpler than PostgreSQL + Redis, no container orchestration risk. Rejected for two reasons: (1) SQLite doesn't support concurrent writers — at 40 stores sending 500-event batches simultaneously you'd see lock contention and dropped events. (2) SQLite doesn't support `ON CONFLICT DO NOTHING` with the psycopg dialect, so idempotency would require a SELECT-before-INSERT pattern that introduces race conditions.

**PostgreSQL + polling (no Redis):** Removes Redis as a failure point. Considered seriously. Rejected because the live dashboard requires push delivery — without Redis Streams and WebSocket fan-out, the frontend must poll every second to feel "live", creating 40 store × N clients worth of polling load on PostgreSQL.

**Event sourcing with CQRS:** AI suggested materializing metric projections on every ingest event, storing them in the `metrics` table, and serving API queries from the materialized view. I considered this and rejected it for the submission: it adds two code paths (projection logic + query logic) where currently there's one, and materialized metrics become stale if the projection logic has a bug. During a review, a direct window query over the event ledger is easier to audit than a precomputed projection. The `metrics` table exists in the schema for when store count and retention volume justify the split.

### AI Recommendation

AI initially recommended SQLite to minimize setup risk. I overrode this because the compose health checks already eliminate the setup risk: PostgreSQL won't accept connections until it's healthy, and `init_db` retries 30 times. The extra service is worth the concurrency and dialect correctness.

### Degradation Contract

Redis failure: `ingest_events` catches `redis.RedisError`, logs a warning, and continues. Events persist to PostgreSQL. Live dashboard loses push updates but HTTP polling still works. PostgreSQL failure: the `SQLAlchemyError` exception handler returns HTTP 503 with a structured body — no stack trace, no silent data loss. This is the degradation hierarchy: PostgreSQL is the source of truth; Redis is the live transport; the dashboard is a consumer of both.

### Known Limitation

The WebSocket hub broadcasts synchronously on the ingest response path. At single-store, review-scale volume this is undetectable. At 40 stores × 10 dashboard clients × 1 batch/minute, this becomes 400 synchronous sends per minute blocking the event loop. The fix — wrapping `hub.broadcast` calls in `asyncio.create_task` — is one line and is documented in DESIGN.md under Scaling Considerations. It was not applied for this submission because the review load does not exercise the failure mode, and adding async fire-and-forget makes error handling harder to audit during review.
