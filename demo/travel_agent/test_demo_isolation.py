from agent_flight_recorder import FlightRecorder


def test_scenario_10_isolation() -> None:
    rec = FlightRecorder(endpoint="http://127.0.0.1:1", fail_open=True, timeout=0.05)
    with rec.run(agent="travel-agent", goal="Change reservation") as run:
        run.decision(summary="x", reason="y")
        result = "ok"
    assert result == "ok"
