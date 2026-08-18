from __future__ import annotations

import argparse
import os
import time
from typing import Any

from agent_flight_recorder import FlightRecorder

ENDPOINT = os.environ.get("FLIGHT_RECORDER_URL", "http://127.0.0.1:8000")


class MockReservationAPI:
    def get(self, reservation_id: str) -> dict[str, Any]:
        time.sleep(0.824)
        return {
            "id": reservation_id,
            "date": "2026-08-18",
            "status": "confirmed",
            "http_status": 200,
        }

    def change(self, reservation_id: str, new_date: str) -> dict[str, Any]:
        time.sleep(0.12)
        return {"id": reservation_id, "date": new_date, "status": "changed", "http_status": 200}


def _recorder() -> FlightRecorder:
    return FlightRecorder(endpoint=ENDPOINT, fail_open=True, timeout=1.0)


def scenario_a2938(rec: FlightRecorder) -> str:
    """Successful retrieve-reservation story used in README / DoD."""
    api = MockReservationAPI()
    with rec.run(
        agent="travel-agent",
        goal="Change reservation",
        run_id="run_A2938",
        agent_version="1.0",
        session_id="sess_demo",
        tenant_id="local",
    ) as run:
        run.decision(
            summary="Need current reservation details",
            reason="Current reservation details are required before modification",
            decision_type="retrieve_reservation",
            confidence=0.94,
        )
        run.tools_considered(
            [
                {
                    "tool": "search",
                    "status": "rejected",
                    "reason": "Cannot retrieve authenticated reservation",
                },
                {
                    "tool": "reservation_api",
                    "status": "selected",
                    "reason": "Provides authoritative reservation data",
                },
                {
                    "tool": "user_profile",
                    "status": "rejected",
                    "reason": "Does not contain reservation details",
                },
            ]
        )
        run.tool_selected(
            tool="reservation_api",
            reason="Provides authoritative reservation data",
        )
        run.permission_check(
            permission="reservation.read",
            result="allowed",
            resource="reservation",
            policy="travel-agent-policy",
            policy_version="3",
        )
        with run.action(
            tool="reservation_api",
            operation="GET reservation",
            input_metadata={"resource": "reservation", "operation": "GET"},
        ) as action:
            result = api.get("ABC123")
            action.result(
                status="success",
                http_status=result["http_status"],
                output_metadata={"http_status": 200, "fields": ["id", "date", "status"]},
                estimated_cost_usd=0.0041,
            )
        run.evaluate(
            outcome="Reservation retrieved successfully.",
            success=True,
            next_capability="Modify reservation",
        )
    rec.flush()
    return "run_A2938"


def scenario_success_multi(rec: FlightRecorder) -> str:
    with rec.run(
        agent="travel-agent",
        goal="Change my reservation to tomorrow.",
        run_id="run_success_multi",
        agent_version="1.0",
    ) as run:
        run.decision(
            summary="Need current reservation details",
            reason="Reservation must be retrieved before modification",
        )
        run.tools_considered(
            [
                {"tool": "search", "status": "rejected", "reason": "Not authoritative"},
                {
                    "tool": "reservation_api",
                    "status": "selected",
                    "reason": "Authoritative reservation information",
                },
            ]
        )
        run.tool_selected(tool="reservation_api", reason="Authoritative reservation information")
        run.permission_check(
            permission="reservation.read",
            result="allowed",
            resource="reservation",
            policy="travel-agent-policy",
            policy_version="3",
        )
        with run.action(tool="reservation_api", operation="GET reservation") as action:
            MockReservationAPI().get("ABC123")
            action.result(status="success", http_status=200, estimated_cost_usd=0.0041)
        run.evaluate(outcome="Reservation retrieved", success=True, next_capability="Modify reservation")
        run.decision(
            summary="Change date to tomorrow",
            reason="User asked to move the reservation",
        )
        run.tools_considered(
            [
                {
                    "tool": "change_availability",
                    "status": "selected",
                    "reason": "Updates reservation date",
                }
            ]
        )
        run.tool_selected(tool="change_availability", reason="Updates reservation date")
        run.permission_check(
            permission="reservation.modify",
            result="allowed",
            resource="reservation",
            policy="travel-agent-policy",
            policy_version="3",
        )
        with run.action(tool="change_availability", operation="POST change") as action:
            MockReservationAPI().change("ABC123", "2026-08-19")
            action.result(status="success", http_status=200, estimated_cost_usd=0.002)
        run.evaluate(outcome="Reservation changed to tomorrow", success=True)
    rec.flush()
    return "run_success_multi"


def scenario_tools_considered(rec: FlightRecorder) -> str:
    return scenario_a2938(rec)


def scenario_tool_rejected_permission(rec: FlightRecorder) -> str:
    with rec.run(
        agent="travel-agent",
        goal="Modify reservation",
        run_id="run_tool_rejected",
    ) as run:
        run.decision(summary="Need modify capability", reason="User requested a date change")
        run.tools_considered(
            [
                {
                    "tool": "change_availability",
                    "status": "rejected",
                    "reason": "Missing reservation.modify permission",
                },
                {
                    "tool": "reservation_api",
                    "status": "selected",
                    "reason": "Read-only access is still allowed",
                },
            ]
        )
        run.tool_selected(tool="reservation_api", reason="Read-only access is still allowed")
        run.permission_check(
            permission="reservation.modify",
            result="denied",
            resource="reservation",
            reason="role cannot modify",
            policy="travel-agent-policy",
            policy_version="3",
        )
        run.evaluate(outcome="Modify path rejected; remaining on read-only", success=False)
    rec.flush()
    return "run_tool_rejected"


def scenario_permission_denied(rec: FlightRecorder) -> str:
    with rec.run(agent="travel-agent", goal="Change reservation", run_id="run_denied") as run:
        run.decision(summary="Modify reservation", reason="User requested a change")
        run.tool_selected(tool="change_availability", reason="Directly applies the date change")
        run.permission_check(
            permission="reservation.modify",
            result="denied",
            resource="reservation",
            reason="policy denied modify",
            policy="travel-agent-policy",
            policy_version="3",
        )
        run.evaluate(outcome="Blocked by authorization", success=False)
    rec.flush()
    return "run_denied"


def scenario_timeout(rec: FlightRecorder) -> str:
    with rec.run(agent="travel-agent", goal="Change reservation", run_id="run_timeout") as run:
        run.decision(summary="Retrieve reservation", reason="Need current details")
        run.tool_selected(tool="reservation_api", reason="Authoritative source")
        run.permission_check(
            permission="reservation.read",
            result="allowed",
            resource="reservation",
            policy="travel-agent-policy",
            policy_version="3",
        )
        with run.action(tool="reservation_api", operation="GET reservation") as action:
            action.result(
                status="error",
                error_type="TimeoutError",
                failure_kind="TIMEOUT",
                estimated_cost_usd=0.0,
            )
        run.evaluate(outcome="Reservation API timed out", success=False)
    rec.flush()
    return "run_timeout"


def scenario_strategy_change(rec: FlightRecorder) -> str:
    with rec.run(agent="travel-agent", goal="Change reservation", run_id="run_retry") as run:
        run.decision(summary="Try search first", reason="Search is cheaper")
        run.tool_selected(tool="search", reason="Low cost lookup")
        with run.action(tool="search", operation="query") as action:
            action.result(status="error", error_type="ToolError", failure_kind="TOOL_ERROR")
        run.decision(
            summary="Fall back to reservation API",
            reason="Search failed with a tool error",
        )
        run.tools_considered(
            [
                {"tool": "search", "status": "rejected", "reason": "Previous attempt failed"},
                {
                    "tool": "reservation_api",
                    "status": "selected",
                    "reason": "Authoritative fallback",
                },
            ]
        )
        run.tool_selected(tool="reservation_api", reason="Authoritative fallback")
        run.permission_check(
            permission="reservation.read",
            result="allowed",
            resource="reservation",
            policy="travel-agent-policy",
            policy_version="3",
        )
        with run.action(tool="reservation_api", operation="GET reservation") as action:
            action.result(status="success", http_status=200, estimated_cost_usd=0.0041)
        run.evaluate(outcome="Recovered via reservation_api", success=True)
    rec.flush()
    return "run_retry"


def scenario_long(rec: FlightRecorder) -> str:
    with rec.run(agent="travel-agent", goal="Plan a multi-step change", run_id="run_long") as run:
        for i in range(1, 5):
            run.decision(
                summary=f"Decision {i}",
                reason=f"Recorded reason {i}",
            )
            run.llm_call(model="mock-llm", duration_ms=50 + i, estimated_cost_usd=0.0002)
        run.evaluate(outcome="Completed long planning loop", success=True)
    rec.flush()
    return "run_long"


def scenario_insufficient(rec: FlightRecorder) -> str:
    with rec.run(agent="travel-agent", goal="unknown", run_id="run_insufficient") as run:
        with run.action(tool="search", operation="GET") as action:
            action.result(status="success")
    rec.flush()
    return "run_insufficient"


def scenario_redaction(rec: FlightRecorder) -> str:
    with rec.run(
        agent="travel-agent",
        goal="Change reservation",
        run_id="run_redaction",
        metadata={"authorization": "Bearer should-redact", "password": "hunter2"},
    ) as run:
        run.decision(
            summary="Need details",
            reason="User token abc should be redacted if labeled",
        )
        with run.action(
            tool="reservation_api",
            operation="GET reservation",
            input_metadata={"api_key": "sk-live-demo", "resource": "reservation"},
        ) as action:
            action.result(status="success", output_metadata={"ok": True})
    rec.flush()
    return "run_redaction"


def scenario_backend_down() -> str:
    rec = FlightRecorder(endpoint="http://127.0.0.1:1", fail_open=True, timeout=0.05)

    def agent() -> str:
        with rec.run(agent="travel-agent", goal="Change reservation") as run:
            run.decision(summary="continue anyway", reason="recorder must not be on the critical path")
        return "agent-ok"

    result = agent()
    rec.flush()
    if result != "agent-ok":
        raise RuntimeError("agent failed when recorder was down")
    return "recorder_unavailable_isolated"


SCENARIOS = {
    "1": ("Successful execution with multiple steps", scenario_success_multi),
    "2": ("Multiple tools considered; one selected", scenario_a2938),
    "3": ("Tool rejected due to missing permission", scenario_tool_rejected_permission),
    "4": ("Permission denied", scenario_permission_denied),
    "5": ("Tool timeout", scenario_timeout),
    "6": ("Strategy change after tool failure", scenario_strategy_change),
    "7": ("Long execution with multiple decisions", scenario_long),
    "8": ("Insufficient recorded evidence", scenario_insufficient),
    "9": ("Sensitive data redaction", scenario_redaction),
    "10": ("Recorder backend unavailable", None),
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Agent Flight Recorder travel-agent demo")
    parser.add_argument("--scenario", default="all", help="1-10 or all")
    args = parser.parse_args()
    rec = _recorder()
    ran: list[str] = []
    if args.scenario in {"all", "2", "A2938", "a2938"}:
        ran.append(scenario_a2938(rec))
    if args.scenario in {"all", "1"}:
        ran.append(scenario_success_multi(rec))
    if args.scenario in {"all", "3"}:
        ran.append(scenario_tool_rejected_permission(rec))
    if args.scenario in {"all", "4"}:
        ran.append(scenario_permission_denied(rec))
    if args.scenario in {"all", "5"}:
        ran.append(scenario_timeout(rec))
    if args.scenario in {"all", "6"}:
        ran.append(scenario_strategy_change(rec))
    if args.scenario in {"all", "7"}:
        ran.append(scenario_long(rec))
    if args.scenario in {"all", "8"}:
        ran.append(scenario_insufficient(rec))
    if args.scenario in {"all", "9"}:
        ran.append(scenario_redaction(rec))
    if args.scenario in {"all", "10"}:
        ran.append(scenario_backend_down())
    rec.flush()
    print("Recorded:", ", ".join(ran))


if __name__ == "__main__":
    main()
