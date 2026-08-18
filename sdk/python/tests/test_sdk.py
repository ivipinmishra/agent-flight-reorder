from __future__ import annotations

import asyncio

from agent_flight_recorder import FlightRecorder
from agent_flight_recorder import recorder as default_recorder


def test_fail_open_does_not_raise() -> None:
    rec = FlightRecorder(endpoint="http://127.0.0.1:9", fail_open=True, timeout=0.05)

    def agent_work() -> str:
        with rec.run(agent="demo", goal="do a thing") as run:
            run.decision(summary="think", reason="because recorded")
            run.tools_considered(
                [{"tool": "search", "status": "rejected", "reason": "no auth"}]
            )
            run.tool_selected(tool="search", reason="none better")
            with run.action(tool="search", operation="GET") as action:
                action.result(status="success")
            run.evaluate(outcome="ok", success=True)
        return "business-result"

    assert agent_work() == "business-result"


def test_contextvar_nested_parent() -> None:
    rec = FlightRecorder(endpoint="http://127.0.0.1:9", fail_open=True, timeout=0.05)
    with rec.run(agent="parent", goal="parent goal", run_id="run_parent") as parent:
        with rec.run(agent="child", goal="child goal") as child:
            assert child.parent_run_id == parent.run_id


def test_async_run_context() -> None:
    rec = FlightRecorder(endpoint="http://127.0.0.1:9", fail_open=True, timeout=0.05)

    async def work() -> str:
        async with rec.run(agent="async-agent", goal="async") as run:
            run.decision(summary="go", reason="recorded")
        return "ok"

    assert asyncio.run(work()) == "ok"


def test_default_export_exists() -> None:
    assert default_recorder.fail_open is True
