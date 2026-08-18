from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.storage.models import EventRow, RunRow, StepRow


def _order_key(step: StepRow) -> tuple[datetime, int, datetime, str]:
    from datetime import UTC

    ts = step.started_at or datetime.min.replace(tzinfo=UTC)
    seq = step.sequence if step.sequence is not None else 10**9
    ingested = step.ingested_at or datetime.min.replace(tzinfo=UTC)
    return (ts, seq, ingested, step.step_id)


def load_run(session: Session, run_id: str) -> RunRow | None:
    return session.get(RunRow, run_id)


def load_steps(session: Session, run_id: str) -> list[StepRow]:
    steps = list(session.scalars(select(StepRow).where(StepRow.run_id == run_id)).all())
    return sorted(steps, key=_order_key)


def load_step(session: Session, run_id: str, step_id: str) -> StepRow | None:
    return session.get(StepRow, (run_id, step_id))


def timeline_payload(session: Session, run_id: str) -> dict[str, Any] | None:
    run = load_run(session, run_id)
    if run is None:
        return None
    steps = load_steps(session, run_id)
    return {
        "run_id": run.run_id,
        "status": run.status,
        "agent_id": run.agent_id,
        "goal": run.goal,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "total_latency_ms": run.total_latency_ms,
        "estimated_cost_usd": run.estimated_cost_usd,
        "parent_run_id": run.parent_run_id,
        "trace_id": run.trace_id,
        "steps": [_step_summary(step) for step in steps],
    }


def _step_summary(step: StepRow) -> dict[str, Any]:
    data = (step.extra or {}).get("data") or {}
    return {
        "step_id": step.step_id,
        "step_type": step.step_type,
        "sequence": step.sequence,
        "attempt": step.attempt,
        "parent_step_id": step.parent_step_id,
        "started_at": step.started_at.isoformat() if step.started_at else None,
        "completed_at": step.completed_at.isoformat() if step.completed_at else None,
        "duration_ms": step.duration_ms,
        "status": step.status,
        "summary": step.summary,
        "failure_kind": step.failure_kind,
        "estimated_cost_usd": step.estimated_cost_usd,
        "tool": data.get("tool"),
        "operation": data.get("operation"),
        "permission": data.get("permission"),
        "decision": data.get("decision"),
        "display": _display_line(step, data),
    }


def _display_line(step: StepRow, data: dict[str, Any]) -> str:
    if step.step_type == "USER_GOAL":
        return str(data.get("goal") or step.summary or "")
    if step.step_type == "DECISION":
        return str(data.get("summary") or step.summary or "")
    if step.step_type == "TOOLS_CONSIDERED":
        tools = data.get("tools") or []
        names = [t.get("tool") for t in tools if isinstance(t, dict)]
        return ", ".join(str(n) for n in names if n)
    if step.step_type == "TOOL_SELECTED":
        return str(data.get("tool") or "")
    if step.step_type == "PERMISSION_CHECK":
        perm = data.get("permission") or ""
        decision = str(data.get("decision") or step.status or "").upper()
        return f"{perm} → {decision}".strip(" →")
    if step.step_type == "ACTION":
        return str(data.get("operation") or data.get("tool") or "")
    if step.step_type == "RESULT":
        return str(data.get("status") or step.status or "")
    if step.step_type == "EVALUATION":
        return str(data.get("outcome") or step.summary or "")
    return step.summary or step.step_type


def inspector_payload(session: Session, run_id: str, step_id: str) -> dict[str, Any] | None:
    run = load_run(session, run_id)
    step = load_step(session, run_id, step_id)
    if run is None or step is None:
        return None
    events = list(
        session.scalars(
            select(EventRow)
            .where(EventRow.run_id == run_id, EventRow.step_id == step_id)
            .order_by(EventRow.timestamp, EventRow.event_id)
        ).all()
    )
    data = (step.extra or {}).get("data") or {}
    related = [
        s.step_id
        for s in load_steps(session, run_id)
        if s.parent_step_id == step.step_id or s.step_id == step.parent_step_id
    ]
    return {
        "run_id": run_id,
        "agent_id": run.agent_id,
        "step_id": step.step_id,
        "step_type": step.step_type,
        "timestamp": step.started_at.isoformat() if step.started_at else None,
        "duration_ms": step.duration_ms,
        "status": step.status,
        "failure_kind": step.failure_kind,
        "summary": step.summary,
        "tool": data.get("tool"),
        "operation": data.get("operation"),
        "decision_summary": data.get("summary"),
        "reason": data.get("reason") or data.get("selected_reason"),
        "authorization_result": data.get("decision"),
        "permission": data.get("permission"),
        "policy": data.get("policy"),
        "policy_version": data.get("policy_version"),
        "input_metadata": data.get("input_metadata"),
        "output_metadata": data.get("output_metadata")
        or ((step.extra or {}).get("result") or {}).get("output_metadata"),
        "estimated_cost_usd": step.estimated_cost_usd,
        "errors": data.get("error_type") or step.failure_kind,
        "parent_step_id": step.parent_step_id,
        "attempt": step.attempt,
        "related_step_ids": related,
        "data": data,
        "events": [e.payload for e in events],
    }
