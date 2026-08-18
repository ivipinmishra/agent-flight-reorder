from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.domain.enums import (
    EVENT_TO_STEP,
    SEMANTIC_EVENT_TYPES,
    EventType,
    FailureKind,
    RunStatus,
    StepType,
)
from app.domain.envelope import EventEnvelope
from app.security.redact import redact_envelope
from app.storage.models import EventRow, RunRow, StepRow


class DuplicateEventConflict(Exception):
    def __init__(self, event_id: str) -> None:
        super().__init__(f"event_id {event_id} already exists with a different payload")
        self.event_id = event_id


def _canonical(payload: dict[str, Any]) -> str:
    import json

    return json.dumps(payload, sort_keys=True, default=str)


def _tool_names(event: EventEnvelope) -> list[str]:
    names: list[str] = []
    data = event.data or {}
    if isinstance(data.get("tool"), str):
        names.append(data["tool"])
    tools = data.get("tools")
    if isinstance(tools, list):
        for item in tools:
            if isinstance(item, dict) and isinstance(item.get("tool"), str):
                names.append(item["tool"])
    return names


def _summary_from(event: EventEnvelope) -> str | None:
    data = event.data or {}
    for key in ("summary", "goal", "outcome", "reason", "operation", "tool", "permission"):
        value = data.get(key)
        if isinstance(value, str) and value:
            return value
    if event.event_type is EventType.TOOLS_CONSIDERED:
        tools = data.get("tools")
        if isinstance(tools, list):
            labels = [
                str(item.get("tool"))
                for item in tools
                if isinstance(item, dict) and item.get("tool")
            ]
            if labels:
                return ", ".join(labels)
    return None


def _merge_cost(current: float | None, incoming: float | None) -> float | None:
    if incoming is None:
        return current
    if current is None:
        return incoming
    return current + incoming


def _apply_run_status(run: RunRow, event: EventEnvelope) -> None:
    if event.event_type is EventType.RUN_COMPLETED:
        raw = (event.status or "success").lower()
        if raw in {s.value for s in RunStatus}:
            run.status = raw
        elif event.failure_kind is FailureKind.AUTHORIZATION_DENIED:
            run.status = RunStatus.BLOCKED.value
        else:
            run.status = RunStatus.FAILED.value if event.failure_kind else RunStatus.SUCCESS.value
        run.completed_at = event.timestamp
        if run.started_at:
            run.total_latency_ms = int((run.completed_at - run.started_at).total_seconds() * 1000)
        return

    if event.failure_kind is FailureKind.AUTHORIZATION_DENIED or (
        event.event_type is EventType.PERMISSION_CHECK
        and str(event.data.get("decision", event.status or "")).lower() in {"denied", "blocked"}
    ):
        if run.status == RunStatus.RUNNING.value:
            run.status = RunStatus.BLOCKED.value
        return

    if event.failure_kind and run.status == RunStatus.RUNNING.value:
        run.status = RunStatus.FAILED.value


def _upsert_run(session: Session, event: EventEnvelope) -> RunRow:
    run = session.get(RunRow, event.run_id)
    if run is None:
        run = RunRow(
            run_id=event.run_id,
            status=RunStatus.RUNNING.value,
            extra={},
            tools_used=[],
            step_count=0,
            tool_call_count=0,
        )
        session.add(run)
        session.flush()

    if event.tenant_id:
        run.tenant_id = event.tenant_id
    if event.agent:
        run.agent_id = event.agent.id
        run.agent_version = event.agent.version or run.agent_version
    if event.session_id:
        run.session_id = event.session_id
    if event.parent_run_id:
        run.parent_run_id = event.parent_run_id
    if event.trace_id:
        run.trace_id = event.trace_id
    if event.event_type is EventType.USER_GOAL and isinstance(event.data.get("goal"), str):
        run.goal = event.data["goal"]
    elif event.event_type is EventType.RUN_STARTED and isinstance(event.data.get("goal"), str):
        run.goal = event.data["goal"]
    elif run.goal is None and isinstance(event.data.get("goal"), str):
        run.goal = event.data["goal"]

    if run.started_at is None or event.timestamp < run.started_at:
        if event.event_type is not EventType.RUN_COMPLETED:
            run.started_at = event.timestamp
        elif run.started_at is None:
            run.started_at = event.timestamp

    run.estimated_cost_usd = _merge_cost(run.estimated_cost_usd, event.estimated_cost_usd)
    tools = _tool_names(event)
    if tools:
        merged = list(run.tools_used or [])
        for name in tools:
            if name not in merged:
                merged.append(name)
        run.tools_used = merged
    if event.event_type is EventType.ACTION:
        run.tool_call_count = (run.tool_call_count or 0) + 1
    if event.metadata:
        extra = dict(run.extra or {})
        extra.update({k: v for k, v in event.metadata.items() if k not in extra})
        run.extra = extra
    _apply_run_status(run, event)
    if run.completed_at and run.started_at and run.total_latency_ms is None:
        run.total_latency_ms = int((run.completed_at - run.started_at).total_seconds() * 1000)
    return run


def _upsert_step(session: Session, event: EventEnvelope, ingested_at: datetime) -> None:
    if event.step is None:
        return
    if event.event_type not in SEMANTIC_EVENT_TYPES:
        return

    step_type = EVENT_TO_STEP[event.event_type]
    # RESULT events correlate onto an ACTION step when they share step_id.
    existing = session.get(StepRow, (event.run_id, event.step.id))
    if existing is None:
        existing = StepRow(
            run_id=event.run_id,
            step_id=event.step.id,
            step_type=step_type.value,
            extra={},
            attempt=event.step.attempt,
        )
        session.add(existing)
        session.flush()
        run = session.get(RunRow, event.run_id)
        if run is not None:
            run.step_count = (run.step_count or 0) + 1

    if event.event_type is EventType.RESULT and existing.step_type == StepType.ACTION.value:
        # Keep ACTION as the primary type; attach result into metadata.
        result_meta = dict(existing.extra or {})
        result_meta["result"] = event.data
        existing.extra = result_meta
    elif existing.step_type != step_type.value and event.event_type is not EventType.RESULT:
        existing.step_type = step_type.value

    existing.parent_step_id = event.step.parent_step_id or existing.parent_step_id
    if event.step.sequence is not None:
        existing.sequence = event.step.sequence
    existing.attempt = event.step.attempt
    if existing.started_at is None or event.timestamp < existing.started_at:
        existing.started_at = event.timestamp
    if (
        event.event_type in {EventType.RESULT, EventType.EVALUATION, EventType.PERMISSION_CHECK}
        or event.duration_ms is not None
    ):
        existing.completed_at = event.timestamp
    if event.status:
        existing.status = event.status
    if event.failure_kind:
        existing.failure_kind = event.failure_kind.value
    if event.duration_ms is not None:
        existing.duration_ms = event.duration_ms
    if event.estimated_cost_usd is not None:
        existing.estimated_cost_usd = _merge_cost(existing.estimated_cost_usd, event.estimated_cost_usd)
    summary = _summary_from(event)
    if summary:
        existing.summary = summary
    extra = dict(existing.extra or {})
    extra["data"] = {**(extra.get("data") or {}), **event.data}
    extra["event_type"] = event.event_type.value
    existing.extra = extra
    existing.ingested_at = ingested_at


def ingest_event(
    session: Session,
    envelope: EventEnvelope,
    settings: Settings | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    payload = redact_envelope(envelope.model_dump(mode="json"), settings)
    existing = session.get(EventRow, envelope.event_id)
    if existing is not None:
        if _canonical(existing.payload) == _canonical(payload):
            return {"status": "duplicate", "event_id": envelope.event_id}
        raise DuplicateEventConflict(envelope.event_id)

    ingested_at = datetime.now(envelope.timestamp.tzinfo)
    row = EventRow(
        event_id=envelope.event_id,
        run_id=envelope.run_id,
        step_id=envelope.step.id if envelope.step else None,
        event_type=envelope.event_type.value,
        timestamp=envelope.timestamp,
        ingested_at=ingested_at,
        payload=payload,
    )
    session.add(row)
    redacted = EventEnvelope.model_validate(payload)
    _upsert_run(session, redacted)
    _upsert_step(session, redacted, ingested_at)
    return {"status": "accepted", "event_id": envelope.event_id}


def get_event(session: Session, event_id: str) -> EventRow | None:
    return session.get(EventRow, event_id)


def list_events_for_run(session: Session, run_id: str) -> list[EventRow]:
    stmt = select(EventRow).where(EventRow.run_id == run_id)
    return list(session.scalars(stmt).all())
