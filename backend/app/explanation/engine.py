from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.storage.models import StepRow
from app.timeline.service import load_step, load_steps

INSUFFICIENT = "Insufficient recorded evidence to explain this action."
MAX_LOOKBACK = 50


def _data(step: StepRow) -> dict[str, Any]:
    return (step.extra or {}).get("data") or {}


def _fact(step: StepRow, field: str, value: Any) -> dict[str, Any]:
    return {"source_step_id": step.step_id, "step_type": step.step_type, "field": field, "value": value}


def _evidence_window(steps: list[StepRow], target: StepRow) -> list[StepRow]:
    by_id = {s.step_id: s for s in steps}
    collected: list[StepRow] = []
    seen: set[str] = set()

    cursor: StepRow | None = target
    while cursor is not None and cursor.step_id not in seen:
        collected.append(cursor)
        seen.add(cursor.step_id)
        cursor = by_id.get(cursor.parent_step_id) if cursor.parent_step_id else None

    try:
        idx = steps.index(target)
    except ValueError:
        idx = len(steps)
    for step in reversed(steps[:idx]):
        if len(collected) >= MAX_LOOKBACK:
            break
        if step.step_id not in seen:
            collected.append(step)
            seen.add(step.step_id)
        if step.step_type == "USER_GOAL":
            break
    collected.sort(key=lambda s: (s.started_at or s.ingested_at, s.sequence or 0, s.step_id))
    return collected


def _find(steps: list[StepRow], step_type: str) -> StepRow | None:
    for step in reversed(steps):
        if step.step_type == step_type:
            return step
    return None


def explain_step(session: Session, run_id: str, step_id: str) -> dict[str, Any] | None:
    target = load_step(session, run_id, step_id)
    if target is None:
        return None
    steps = load_steps(session, run_id)
    window = _evidence_window(steps, target)
    data = _data(target)

    decision = _find(window, "DECISION")
    considered = _find(window, "TOOLS_CONSIDERED")
    selected = _find(window, "TOOL_SELECTED")
    permission = _find(window, "PERMISSION_CHECK")
    action = target if target.step_type == "ACTION" else _find(window, "ACTION")
    result = None
    if target.step_type == "ACTION":
        result_meta = (target.extra or {}).get("result")
        if result_meta:
            result = result_meta
    if result is None:
        result_step = _find(window, "RESULT")
        if result_step:
            result = _data(result_step)

    facts: list[dict[str, Any]] = []
    gaps: list[str] = []
    evidence: list[dict[str, Any]] = []

    question = "Why did the agent perform this step?"
    tool = data.get("tool") or ( _data(selected) if selected else {}).get("tool") or (
        _data(action) if action else {}
    ).get("tool")

    if target.step_type in {"ACTION", "TOOL_SELECTED"} and tool:
        if target.step_type == "ACTION":
            question = f"Why did the agent call {tool}?"
        else:
            question = f"Why did the agent select {tool}?"
    elif target.step_type == "PERMISSION_CHECK":
        decision_value = data.get("decision") or target.status
        question = f"Why was permission {data.get('permission')} {decision_value}?"

    if decision:
        if _data(decision).get("summary"):
            facts.append(_fact(decision, "summary", _data(decision)["summary"]))
            evidence.append({"step": "decision", "summary": _data(decision)["summary"]})
        if _data(decision).get("reason"):
            facts.append(_fact(decision, "reason", _data(decision)["reason"]))
            evidence.append({"step": "decision", "reason": _data(decision)["reason"]})

    alternatives_selected: dict[str, Any] | None = None
    alternatives_rejected: list[dict[str, Any]] = []
    if considered:
        tools = _data(considered).get("tools") or []
        evidence.append({"step": "tools_considered", "tools": tools})
        for item in tools:
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "").lower()
            entry = {
                "tool": item.get("tool"),
                "status": item.get("status"),
                "reason": item.get("reason"),
            }
            facts.append(_fact(considered, "tool", entry))
            if status == "selected" or (
                selected and item.get("tool") == _data(selected).get("tool")
            ):
                alternatives_selected = entry
            elif status in {"rejected", "not_selected", ""} or item.get("tool") != (
                _data(selected) if selected is not None else {}
            ).get("tool"):
                if item.get("reason") or status == "rejected":
                    alternatives_rejected.append(entry)

    if selected:
        evidence.append(
            {
                "step": "tool_selected",
                "tool": _data(selected).get("tool"),
                "reason": _data(selected).get("reason"),
            }
        )
        if _data(selected).get("reason"):
            facts.append(_fact(selected, "reason", _data(selected)["reason"]))
        if alternatives_selected is None:
            alternatives_selected = {
                "tool": _data(selected).get("tool"),
                "status": "selected",
                "reason": _data(selected).get("reason"),
            }

    permission_payload: dict[str, Any] | None = None
    if permission:
        pdata = _data(permission)
        permission_payload = {
            "permission": pdata.get("permission"),
            "decision": pdata.get("decision") or permission.status,
            "reason": pdata.get("reason"),
            "policy": pdata.get("policy"),
            "policy_version": pdata.get("policy_version"),
        }
        evidence.append({"step": "permission_check", "result": permission_payload["decision"]})
        facts.append(_fact(permission, "decision", permission_payload["decision"]))

    derived_text: str | None = None
    perm_decision = str((permission_payload or {}).get("decision") or "").lower()
    if perm_decision in {"denied", "blocked"} and permission_payload and permission_payload.get("permission"):
        derived_text = (
            f"The action was not executed because permission {permission_payload['permission']} was denied."
        )
        if permission_payload.get("reason"):
            derived_text += f" Recorded reason: {permission_payload['reason']}"
    elif target.step_type in {"ACTION", "TOOL_SELECTED"}:
        selected_reason = _data(selected).get("reason") if selected is not None else data.get("reason")
        decision_reason = _data(decision).get("reason") if decision is not None else None
        if decision_reason:
            derived_text = f"The agent called {tool} because {decision_reason}"
            if not derived_text.endswith("."):
                derived_text += "."
        elif selected_reason:
            derived_text = f"The agent selected {tool} because {selected_reason}"
            if not derived_text.endswith("."):
                derived_text += "."
        else:
            gaps.append("missing decision.reason and tool_selected.reason")
    elif target.step_type == "PERMISSION_CHECK" and perm_decision:
        if perm_decision in {"denied", "blocked"} and data.get("permission"):
            derived_text = (
                f"The action was not executed because permission {data.get('permission')} was denied."
            )
        else:
            gaps.append("permission allowed is recorded but is not a causal reason")
    else:
        gaps.append("no explanation template applies to this step type with recorded fields")

    if derived_text is None:
        return {
            "question": question,
            "explanation": {
                "kind": "insufficient",
                "text": INSUFFICIENT,
                "insufficient_evidence": True,
            },
            "recorded_facts": facts,
            "alternatives": {"selected": alternatives_selected, "rejected": alternatives_rejected},
            "permission": permission_payload,
            "result": result,
            "gaps": gaps or ["Insufficient recorded evidence to explain this action."],
            "evidence": evidence,
        }

    return {
        "question": question,
        "explanation": {
            "kind": "derived",
            "text": derived_text,
            "insufficient_evidence": False,
        },
        "recorded_facts": facts,
        "alternatives": {"selected": alternatives_selected, "rejected": alternatives_rejected},
        "permission": permission_payload,
        "result": result,
        "gaps": gaps,
        "evidence": evidence,
    }
