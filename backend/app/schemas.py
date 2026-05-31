from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from pydantic import UUID4, BaseModel, ConfigDict, Field, field_validator


class EventType(StrEnum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"
    ZONE_ENTER = "ZONE_ENTER"
    ZONE_EXIT = "ZONE_EXIT"
    ZONE_DWELL = "ZONE_DWELL"
    BILLING_QUEUE_JOIN = "BILLING_QUEUE_JOIN"
    BILLING_QUEUE_ABANDON = "BILLING_QUEUE_ABANDON"
    REENTRY = "REENTRY"


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID4
    store_id: str = Field(min_length=1, max_length=80)
    camera_id: str = Field(min_length=1, max_length=80)
    visitor_id: str = Field(min_length=1, max_length=120)
    event_type: EventType
    timestamp: datetime
    zone_id: str | None = Field(default=None, max_length=120)
    dwell_ms: int = Field(default=0, ge=0)
    is_staff: bool = False
    confidence: float = Field(ge=0, le=1)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_have_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must include timezone")
        return value.astimezone(timezone.utc)

    @field_validator("zone_id")
    @classmethod
    def zone_required_for_zone_events(cls, value: str | None, info):
        event_type = info.data.get("event_type")
        if event_type in {
            EventType.ZONE_ENTER,
            EventType.ZONE_EXIT,
            EventType.ZONE_DWELL,
            EventType.BILLING_QUEUE_JOIN,
            EventType.BILLING_QUEUE_ABANDON,
        } and not value:
            raise ValueError("zone_id is required for zone and queue events")
        return value


class TransactionIn(BaseModel):
    transaction_id: str = Field(min_length=1, max_length=120)
    store_id: str = Field(min_length=1, max_length=80)
    timestamp: datetime
    basket_value_inr: float = Field(ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must include timezone")
        return value.astimezone(timezone.utc)


class IngestRequest(BaseModel):
    events: list[dict[str, Any]] = Field(max_length=500)


class TransactionIngestRequest(BaseModel):
    transactions: list[TransactionIn] = Field(max_length=500)
