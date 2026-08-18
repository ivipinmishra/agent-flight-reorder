from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.explanation.engine import explain_step
from app.metrics.service import summary_metrics
from app.storage.db import get_session, ping_db
from app.storage.models import RunRow
from app.timeline.service import inspector_payload, load_run, load_steps, timeline_payload

router = APIRouter()


def _run_to_dict(run: RunRow) -> dict[str, object]:
    return {
        "run_id": run.run_id,
        "tenant_id": run.tenant_id,
        "agent_id": run.agent_id,
        "agent_version": run.agent_version,
        "session_id": run.session_id,
        "parent_run_id": run.parent_run_id,
        "trace_id": run.trace_id,
        "goal": run.goal,
        "status": run.status,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "total_latency_ms": run.total_latency_ms,
        "estimated_cost_usd": run.estimated_cost_usd,
        "step_count": run.step_count,
        "tool_call_count": run.tool_call_count,
        "tools_used": run.tools_used,
        "metadata": run.extra,
    }


@router.get("/health")
def health(session: Session = Depends(get_session)) -> dict[str, str]:
    ping_db(session)
    return {"status": "ok"}


@router.get("/api/v1/runs")
def list_runs(
    agent: str | None = None,
    status: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
    tool: str | None = None,
    started_from: datetime | None = Query(default=None, alias="from"),
    started_to: datetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    stmt = select(RunRow)
    if agent:
        stmt = stmt.where(RunRow.agent_id == agent)
    if status:
        stmt = stmt.where(RunRow.status == status)
    if session_id:
        stmt = stmt.where(RunRow.session_id == session_id)
    if run_id:
        stmt = stmt.where(RunRow.run_id == run_id)
    if started_from:
        stmt = stmt.where(RunRow.started_at >= started_from)
    if started_to:
        stmt = stmt.where(RunRow.started_at <= started_to)
    if tool:
        stmt = stmt.where(RunRow.tools_used.contains([tool]))
    stmt = stmt.order_by(RunRow.started_at.desc().nulls_last()).limit(limit).offset(offset)
    rows = list(session.scalars(stmt).all())
    return {"runs": [_run_to_dict(r) for r in rows]}


@router.get("/api/v1/runs/{run_id}")
def get_run(run_id: str, session: Session = Depends(get_session)) -> dict[str, object]:
    run = load_run(session, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return _run_to_dict(run)


@router.get("/api/v1/runs/{run_id}/timeline")
def get_timeline(run_id: str, session: Session = Depends(get_session)) -> dict[str, object]:
    payload = timeline_payload(session, run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="run not found")
    return payload


@router.get("/api/v1/runs/{run_id}/steps")
def get_steps(run_id: str, session: Session = Depends(get_session)) -> dict[str, object]:
    if load_run(session, run_id) is None:
        raise HTTPException(status_code=404, detail="run not found")
    steps = load_steps(session, run_id)
    return {
        "steps": [
            {
                "step_id": s.step_id,
                "step_type": s.step_type,
                "sequence": s.sequence,
                "parent_step_id": s.parent_step_id,
                "attempt": s.attempt,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "status": s.status,
                "summary": s.summary,
                "duration_ms": s.duration_ms,
                "estimated_cost_usd": s.estimated_cost_usd,
                "failure_kind": s.failure_kind,
                "metadata": s.extra,
            }
            for s in steps
        ]
    }


@router.get("/api/v1/runs/{run_id}/steps/{step_id}")
def get_step(run_id: str, step_id: str, session: Session = Depends(get_session)) -> dict[str, object]:
    payload = inspector_payload(session, run_id, step_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="step not found")
    return payload


@router.get("/api/v1/runs/{run_id}/steps/{step_id}/explanation")
def get_explanation(
    run_id: str, step_id: str, session: Session = Depends(get_session)
) -> dict[str, object]:
    payload = explain_step(session, run_id, step_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="step not found")
    return payload


@router.get("/api/v1/agents")
def list_agents(session: Session = Depends(get_session)) -> dict[str, object]:
    rows = session.execute(
        select(RunRow.agent_id).where(RunRow.agent_id.is_not(None)).distinct()
    ).all()
    return {"agents": [r[0] for r in rows if r[0]]}


@router.get("/api/v1/tools")
def list_tools(session: Session = Depends(get_session)) -> dict[str, object]:
    rows = session.execute(select(RunRow.tools_used)).all()
    tools: set[str] = set()
    for (used,) in rows:
        if used:
            tools.update(used)
    return {"tools": sorted(tools)}


@router.get("/api/v1/metrics/summary")
def metrics(session: Session = Depends(get_session)) -> dict[str, object]:
    return summary_metrics(session)
