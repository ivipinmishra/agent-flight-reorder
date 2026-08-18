from __future__ import annotations

from collections import defaultdict
from typing import Any, TypedDict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.storage.models import RunRow, StepRow


class ToolAgg(TypedDict):
    steps: int
    cost: float
    has_cost: bool
    durations: list[int]


def summary_metrics(session: Session) -> dict[str, Any]:
    run_count = session.scalar(select(func.count()).select_from(RunRow)) or 0
    by_status_rows = session.execute(
        select(RunRow.status, func.count()).group_by(RunRow.status)
    ).all()
    cost_sum = session.scalar(
        select(func.sum(RunRow.estimated_cost_usd)).where(RunRow.estimated_cost_usd.is_not(None))
    )
    runs_with_cost = session.scalar(
        select(func.count()).select_from(RunRow).where(RunRow.estimated_cost_usd.is_not(None))
    ) or 0
    latency_avg = session.scalar(
        select(func.avg(RunRow.total_latency_ms)).where(RunRow.total_latency_ms.is_not(None))
    )
    by_agent = session.execute(
        select(RunRow.agent_id, func.count(), func.sum(RunRow.estimated_cost_usd)).group_by(
            RunRow.agent_id
        )
    ).all()

    by_day_map: dict[str, dict[str, float | int]] = {}
    for run in session.scalars(select(RunRow).where(RunRow.started_at.is_not(None))):
        assert run.started_at is not None
        day = run.started_at.date().isoformat()
        bucket = by_day_map.setdefault(day, {"runs": 0, "cost": 0.0, "has_cost": 0})
        bucket["runs"] = int(bucket["runs"]) + 1
        if run.estimated_cost_usd is not None:
            bucket["cost"] = float(bucket["cost"]) + float(run.estimated_cost_usd)
            bucket["has_cost"] = 1

    tool_steps: dict[str, ToolAgg] = defaultdict(
        lambda: {"steps": 0, "cost": 0.0, "has_cost": False, "durations": []}
    )
    for step in session.scalars(
        select(StepRow).where(StepRow.step_type.in_(["ACTION", "LLM_CALL", "TOOL_SELECTED"]))
    ):
        data = (step.extra or {}).get("data") or {}
        tool = data.get("tool") or data.get("model")
        if not tool:
            continue
        bucket_t = tool_steps[str(tool)]
        bucket_t["steps"] += 1
        if step.estimated_cost_usd is not None:
            bucket_t["cost"] += float(step.estimated_cost_usd)
            bucket_t["has_cost"] = True
        if step.duration_ms is not None:
            bucket_t["durations"].append(step.duration_ms)

    return {
        "run_count": run_count,
        "runs_by_status": {str(status): count for status, count in by_status_rows},
        "estimated_cost_usd_sum": float(cost_sum) if cost_sum is not None else None,
        "runs_with_estimated_cost": runs_with_cost,
        "avg_latency_ms": float(latency_avg) if latency_avg is not None else None,
        "estimated_cost_by_agent": [
            {
                "agent_id": agent_id,
                "runs": count,
                "estimated_cost_usd": float(cost) if cost is not None else None,
            }
            for agent_id, count, cost in by_agent
        ],
        "estimated_cost_by_tool": [
            {
                "tool": tool,
                "steps": values["steps"],
                "estimated_cost_usd": values["cost"] if values["has_cost"] else None,
                "avg_duration_ms": (
                    sum(values["durations"]) / len(values["durations"])
                    if values["durations"]
                    else None
                ),
            }
            for tool, values in sorted(tool_steps.items())
        ],
        "estimated_cost_by_day": [
            {
                "day": day,
                "runs": values["runs"],
                "estimated_cost_usd": float(values["cost"]) if values["has_cost"] else None,
            }
            for day, values in sorted(by_day_map.items())
        ],
        "note": "estimated_cost_usd values are caller-supplied estimates, not billing records.",
    }
