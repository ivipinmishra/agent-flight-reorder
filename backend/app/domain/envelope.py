from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.domain.enums import CapturePolicy, EventType, FailureKind


class AgentRef(BaseModel):
    id: str
    version: str | None = None


class StepRef(BaseModel):
    id: str
    sequence: int | None = None
    parent_step_id: str | None = None
    attempt: int = 0


class EventEnvelope(BaseModel):
    event_id: str = Field(min_length=1, max_length=128)
    run_id: str = Field(min_length=1, max_length=128)
    timestamp: datetime
    event_type: EventType
    tenant_id: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    agent: AgentRef | None = None
    session_id: str | None = None
    parent_run_id: str | None = None
    step: StepRef | None = None
    status: str | None = None
    failure_kind: FailureKind | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    estimated_cost_usd: float | None = Field(default=None, ge=0)
    data: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware UTC")
        return value


class BatchIngestRequest(BaseModel):
    events: list[EventEnvelope]


class CaptureAwareData(BaseModel):
    capture_policy: CapturePolicy = CapturePolicy.METADATA_ONLY
