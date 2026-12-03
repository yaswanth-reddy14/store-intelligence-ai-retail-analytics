from __future__ import annotations

import json
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from secrets import compare_digest
from uuid import uuid4

import redis
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from .analytics import compute_funnel, compute_heatmap, compute_metrics, detect_anomalies
from .db import Event, SessionLocal, Store, Transaction, Visitor, engine, init_db
from .schemas import EventIn, IngestRequest, TransactionIngestRequest

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("store-intelligence")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
redis_client = redis.Redis.from_url(
    REDIS_URL, decode_responses=True, socket_connect_timeout=1, socket_timeout=1
)
cors_origins = [
    origin.strip() for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://localhost:5173"
    ).split(",") if origin.strip()
]
ingest_header = APIKeyHeader(name="X-Ingest-Key", auto_error=False)


def authorize_ingest(supplied_key: str | None = Depends(ingest_header)) -> None:
    key = os.getenv("INGEST_API_KEY")
    if not key:
        raise HTTPException(503, "Ingestion is unavailable until an API key is configured.")
    if not supplied_key or not compare_digest(supplied_key.encode(), key.encode()):
        raise HTTPException(401, "A valid ingestion key is required.")


class SocketHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.clients.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.clients.discard(websocket)

    async def broadcast(self, payload: dict) -> None:
        dead = []
        for client in tuple(self.clients):
            try:
                await client.send_json(payload)
            except Exception:
                dead.append(client)
        for client in dead:
            self.disconnect(client)


hub = SocketHub()


def _layout() -> dict:
    path = Path(os.getenv("STORE_LAYOUT_PATH", "/app/config/store_layout.json"))
    if not path.exists():
        path = Path("config/store_layout.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"stores": []}


def _seed_events(db) -> timedelta | None:
    """
    Seed real pipeline events from events.jsonl, rebased to the current time window.
    Returns the rebase offset so _seed_transactions can use the same offset and
    preserve the relative timing required for POS-to-billing-zone correlation.
    Returns None if seeding was skipped (already seeded or no file).
    """
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    if db.scalar(select(Event.event_id).where(Event.timestamp >= since).limit(1)):
        return None
    seed_path = Path(os.getenv("EVENTS_SEED_PATH", "events.jsonl"))
    if not seed_path.exists() or seed_path.is_dir():
        return None
    raw = [json.loads(line) for line in seed_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not raw:
        return None
    anchor = min(datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")) for e in raw)
    offset = datetime.now(timezone.utc) - anchor
    for e in raw:
        original_ts = datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00"))
        rebased_ts = original_ts + offset
        db.add(Event(
            event_id=str(uuid4()),
            store_id=e["store_id"],
            camera_id=e.get("camera_id"),
            visitor_id=e["visitor_id"],
            event_type=e["event_type"],
            timestamp=rebased_ts,
            zone_id=e.get("zone_id"),
            dwell_ms=e.get("dwell_ms", 0),
            is_staff=e.get("is_staff", False),
            confidence=e.get("confidence", 1.0),
            event_metadata=e.get("metadata", {}),
        ))
    db.commit()
    logger.info(json.dumps({"event": "seed_complete", "count": len(raw)}))
    return offset


def _seed_transactions(db, events_offset: timedelta | None) -> None:
    """
    Seed real POS transactions from pos_transactions.jsonl, applying the same
    rebase offset as _seed_events so POS-to-billing correlation windows are preserved.
    If events_offset is None (events were already seeded), transactions are rebased
    independently to keep them within the 24-hour analytics window.
    """
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    if db.scalar(select(Transaction.transaction_id).where(Transaction.timestamp >= since).limit(1)):
        return
    seed_path = Path(os.getenv("POS_SEED_PATH", "pos_transactions.jsonl"))
    if not seed_path.exists() or seed_path.is_dir():
        return
    raw = [json.loads(line) for line in seed_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not raw:
        return
    if events_offset is not None:
        offset = events_offset
    else:
        # No shared offset — rebase so the earliest transaction sits 20 min ago.
        parsed = [datetime.fromisoformat(t["timestamp"]).astimezone(timezone.utc) for t in raw]
        oldest = min(parsed)
        offset = (datetime.now(timezone.utc) - timedelta(minutes=20)) - oldest
    for t in raw:
        original_ts = datetime.fromisoformat(t["timestamp"]).astimezone(timezone.utc)
        rebased_ts = original_ts + offset
        statement = (
            insert(Transaction)
            .values(
                transaction_id=t["transaction_id"],
                store_id=t["store_id"],
                timestamp=rebased_ts,
                basket_value_inr=float(t.get("basket_value_inr", 0)),
                transaction_metadata=t.get("metadata", {}),
            )
            .on_conflict_do_nothing(index_elements=["transaction_id"])
        )
        db.execute(statement)
    db.commit()
    logger.info(json.dumps({"event": "pos_seed_complete", "count": len(raw)}))


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    layout = _layout()
    with SessionLocal() as db:
        for item in layout.get("stores", []):
            if not db.get(Store, item["store_id"]):
                db.add(Store(store_id=item["store_id"], name=item.get("name", ""), city=item.get("city", ""), layout=item))
        db.commit()
        offset = _seed_events(db)
        _seed_transactions(db, offset)
    yield


app = FastAPI(title="Purplle Store Intelligence API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def observability(request: Request, call_next):
    trace_id = request.headers.get("x-trace-id", str(uuid4()))
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["x-trace-id"] = trace_id
        return response
    finally:
        logger.info(json.dumps({
            "trace_id": trace_id,
            "store_id": request.path_params.get("store_id"),
            "endpoint": request.url.path,
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "status_code": status_code,
            "event_count": getattr(request.state, "event_count", None),
        }))


@app.exception_handler(SQLAlchemyError)
async def db_unavailable(_: Request, exc: SQLAlchemyError):
    logger.error(json.dumps({"error": "database_unavailable", "detail": exc.__class__.__name__}))
    return JSONResponse(status_code=503, content={"error": "database_unavailable", "message": "PostgreSQL is unavailable"})


def _event_dict(row: Event) -> dict:
    return {
        "event_id": row.event_id, "store_id": row.store_id, "camera_id": row.camera_id,
        "visitor_id": row.visitor_id, "event_type": row.event_type, "timestamp": row.timestamp,
        "zone_id": row.zone_id, "dwell_ms": row.dwell_ms, "is_staff": row.is_staff,
        "confidence": row.confidence, "metadata": row.event_metadata,
    }


def _window_rows(store_id: str, hours: int = 24):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    with SessionLocal() as db:
        events = list(db.scalars(select(Event).where(Event.store_id == store_id, Event.timestamp >= since)))
        transactions = list(db.scalars(select(Transaction).where(Transaction.store_id == store_id, Transaction.timestamp >= since)))
    return events, transactions


@app.post("/events/ingest", dependencies=[Depends(authorize_ingest)])
async def ingest_events(request: IngestRequest, req: Request):
    accepted, duplicates, errors, outgoing = 0, 0, [], []
    with SessionLocal() as db:
        batch_visitors: dict[str, Visitor] = {}
        for index, raw in enumerate(request.events):
            try:
                event = EventIn.model_validate(raw)
            except ValidationError as exc:
                errors.append({"index": index, "event_id": raw.get("event_id"), "errors": exc.errors(include_url=False)})
                continue
            values = event.model_dump(mode="python")
            values["event_id"] = str(event.event_id)
            values["event_metadata"] = values.pop("metadata")
            statement = insert(Event).values(**values).on_conflict_do_nothing(index_elements=["event_id"]).returning(Event.event_id)
            inserted_id = db.execute(statement).scalar_one_or_none()
            if inserted_id:
                accepted += 1
                outgoing.append(event.model_dump(mode="json"))
                visitor = batch_visitors.get(event.visitor_id) or db.get(Visitor, event.visitor_id)
                if not visitor:
                    visitor = Visitor(visitor_id=event.visitor_id, store_id=event.store_id, first_seen=event.timestamp, last_seen=event.timestamp, is_staff=event.is_staff)
                    db.add(visitor)
                else:
                    visitor.last_seen, visitor.is_staff = event.timestamp, visitor.is_staff or event.is_staff
                batch_visitors[event.visitor_id] = visitor
            else:
                duplicates += 1
        db.commit()
    req.state.event_count = accepted
    for event in outgoing:
        try:
            redis_client.xadd("store-events", {"event": json.dumps(event, default=str)}, maxlen=10000)
        except redis.RedisError:
            logger.warning(json.dumps({"warning": "redis_publish_failed"}))
        await hub.broadcast({"channel": "events", "payload": event})
    for store_id in sorted({event["store_id"] for event in outgoing}):
        store_events, store_transactions = _window_rows(store_id)
        await hub.broadcast({"channel": "metrics", "payload": {"store_id": store_id, **compute_metrics(store_events, store_transactions)}})
        await hub.broadcast({"channel": "anomalies", "payload": {"store_id": store_id, "anomalies": detect_anomalies(store_events, store_transactions)}})
    return {"accepted": accepted, "duplicates": duplicates, "rejected": len(errors), "errors": errors}


@app.post("/transactions/ingest", dependencies=[Depends(authorize_ingest)])
async def ingest_transactions(request: TransactionIngestRequest):
    accepted, duplicates = 0, 0
    with SessionLocal() as db:
        for transaction in request.transactions:
            values = transaction.model_dump(mode="python")
            values["transaction_metadata"] = values.pop("metadata")
            statement = insert(Transaction).values(**values).on_conflict_do_nothing(index_elements=["transaction_id"]).returning(Transaction.transaction_id)
            inserted_id = db.execute(statement).scalar_one_or_none()
            accepted += int(bool(inserted_id))
            duplicates += int(not inserted_id)
        db.commit()
    return {"accepted": accepted, "duplicates": duplicates}


@app.get("/stores/{store_id}/metrics")
async def metrics(store_id: str):
    events, transactions = _window_rows(store_id)
    return {"store_id": store_id, "window": "24h", **compute_metrics(events, transactions)}


@app.get("/metrics")
async def acceptance_metrics(store_id: str = "ST1008"):
    return await metrics(store_id)


@app.get("/stores/{store_id}/funnel")
async def funnel(store_id: str):
    events, transactions = _window_rows(store_id)
    return {"store_id": store_id, **compute_funnel(events, transactions)}


@app.get("/stores/{store_id}/heatmap")
async def heatmap(store_id: str):
    events, _ = _window_rows(store_id)
    return {"store_id": store_id, **compute_heatmap(events)}


@app.get("/stores/{store_id}/anomalies")
async def anomalies(store_id: str):
    events, transactions = _window_rows(store_id, hours=24 * 7)
    known_zones = []
    with SessionLocal() as db:
        store = db.get(Store, store_id)
        known_zones = [zone["zone_id"] for zone in (store.layout.get("zones", []) if store else []) if zone["zone_id"] != "ENTRY"]
    return {"store_id": store_id, "anomalies": detect_anomalies(events, transactions, known_zones)}


@app.get("/stores/{store_id}/events")
async def recent_events(store_id: str, limit: int = Query(100, ge=1, le=500)):
    with SessionLocal() as db:
        rows = db.scalars(select(Event).where(Event.store_id == store_id).order_by(Event.timestamp.desc()).limit(limit))
        return {"events": [_event_dict(row) for row in rows]}


@app.get("/", include_in_schema=False)
async def root():
    return {
        "service": "Purplle Store Intelligence API",
        "status": "ok",
        "docs": "/docs",
        "health": "/health",
        "dashboard": "https://store-intelligence-gamma.vercel.app",
    }


@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        postgres = "ok"
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={"api": "ok", "postgresql": "unavailable", "redis": "unknown", "feeds": []},
        )
    try:
        redis_status = "ok" if redis_client.ping() else "unavailable"
    except redis.RedisError:
        redis_status = "unavailable"
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        stores = list(db.scalars(select(Store)))
        latest = {store.store_id: db.scalar(select(Event.timestamp).where(Event.store_id == store.store_id).order_by(Event.timestamp.desc()).limit(1)) for store in stores}
    feeds = [{
        "store_id": store_id,
        "last_event_timestamp": timestamp,
        "warning": "STALE_FEED" if timestamp is None or now - (timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=timezone.utc)) > timedelta(minutes=10) else None,
    } for store_id, timestamp in latest.items()]
    return {"api": "ok", "postgresql": postgres, "redis": redis_status, "feeds": feeds}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if origin and origin not in cors_origins:
        await websocket.close(code=1008)
        return
    await hub.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(websocket)
