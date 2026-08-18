from datetime import timedelta

from app.domain.enums import EventType, FailureKind
from app.storage.db import get_engine
from app.storage.models import EventRow
from app.storage.retention import retain
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conftest import make_event, utcnow


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ingest_and_get_run(client: TestClient) -> None:
    event = make_event(
        event_id="evt_1",
        event_type=EventType.USER_GOAL,
        data={"goal": "Change reservation"},
        run_id="run_A2938",
        step_id="step_001",
        sequence=1,
    )
    response = client.post("/api/v1/events", json=event.model_dump(mode="json"))
    assert response.status_code == 200
    assert response.json()["status"] == "accepted"
    got = client.get("/api/v1/runs/run_A2938")
    assert got.status_code == 200
    body = got.json()
    assert body["goal"] == "Change reservation"
    assert body["agent_id"] == "travel-agent"
    assert body["status"] == "running"


def test_idempotent_duplicate(client: TestClient) -> None:
    event = make_event(event_id="evt_dup", data={"summary": "same"})
    payload = event.model_dump(mode="json")
    assert client.post("/api/v1/events", json=payload).json()["status"] == "accepted"
    again = client.post("/api/v1/events", json=payload)
    assert again.status_code == 200
    assert again.json()["status"] == "duplicate"


def test_duplicate_conflict(client: TestClient) -> None:
    event = make_event(event_id="evt_conflict", data={"summary": "one"})
    client.post("/api/v1/events", json=event.model_dump(mode="json"))
    other = make_event(event_id="evt_conflict", data={"summary": "two"})
    response = client.post("/api/v1/events", json=other.model_dump(mode="json"))
    assert response.status_code == 409


def test_unknown_event_type_rejected(client: TestClient) -> None:
    payload = make_event(event_id="evt_bad").model_dump(mode="json")
    payload["event_type"] = "scratchpad"
    response = client.post("/api/v1/events", json=payload)
    assert response.status_code == 422


def test_naive_timestamp_rejected(client: TestClient) -> None:
    payload = make_event(event_id="evt_naive").model_dump(mode="json")
    payload["timestamp"] = "2026-08-18T10:15:00"
    response = client.post("/api/v1/events", json=payload)
    assert response.status_code == 422


def test_batch_per_item(client: TestClient) -> None:
    e1 = make_event(event_id="evt_b1", data={"summary": "a"}).model_dump(mode="json")
    e2 = make_event(event_id="evt_b2", data={"summary": "b"}).model_dump(mode="json")
    response = client.post("/api/v1/events/batch", json={"events": [e1, e2]})
    assert response.status_code == 200
    results = response.json()["results"]
    assert [r["status"] for r in results] == ["accepted", "accepted"]


def test_out_of_order_timeline(client: TestClient) -> None:
    t0 = utcnow()
    later = make_event(
        event_id="evt_later",
        step_id="step_002",
        sequence=2,
        timestamp=t0 + timedelta(seconds=2),
        data={"summary": "later decision"},
    )
    earlier = make_event(
        event_id="evt_earlier",
        step_id="step_001",
        sequence=1,
        timestamp=t0,
        event_type=EventType.USER_GOAL,
        data={"goal": "Change reservation"},
    )
    client.post("/api/v1/events", json=later.model_dump(mode="json"))
    client.post("/api/v1/events", json=earlier.model_dump(mode="json"))
    timeline = client.get("/api/v1/runs/run_test/timeline").json()
    types = [s["step_type"] for s in timeline["steps"]]
    assert types == ["USER_GOAL", "DECISION"]


def test_permission_denied_blocks_run(client: TestClient) -> None:
    event = make_event(
        event_id="evt_denied",
        event_type=EventType.PERMISSION_CHECK,
        data={
            "permission": "reservation.modify",
            "resource": "reservation",
            "decision": "denied",
            "reason": "policy rejection",
            "policy": "travel-agent-policy",
            "policy_version": "3",
        },
        failure_kind=FailureKind.AUTHORIZATION_DENIED,
        status="denied",
    )
    client.post("/api/v1/events", json=event.model_dump(mode="json"))
    run = client.get("/api/v1/runs/run_test").json()
    assert run["status"] == "blocked"


def test_redaction_and_auth_header_drop(client: TestClient) -> None:
    event = make_event(
        event_id="evt_secret",
        data={
            "summary": "ok",
            "password": "hunter2",
            "token": "abc",
            "capture_policy": "METADATA_ONLY",
            "input": {"pnr": "should-drop"},
        },
        metadata={"Authorization": "Bearer super-secret", "note": "keep"},
    )
    client.post("/api/v1/events", json=event.model_dump(mode="json"))
    step = client.get("/api/v1/runs/run_test/steps/step_001").json()
    data = step["data"]
    assert data["password"] == "[REDACTED]"
    assert data["token"] == "[REDACTED]"
    assert "input" not in data
    assert "Authorization" not in (step.get("events") or [{}])[0].get("metadata", {})


def test_cost_and_metrics_null_not_zero(client: TestClient) -> None:
    client.post(
        "/api/v1/events",
        json=make_event(event_id="evt_nocost", data={"summary": "no cost"}).model_dump(mode="json"),
    )
    run = client.get("/api/v1/runs/run_test").json()
    assert run["estimated_cost_usd"] is None
    metrics = client.get("/api/v1/metrics/summary").json()
    assert metrics["estimated_cost_usd_sum"] is None
    assert "billing" in metrics["note"].lower() or "estimate" in metrics["note"].lower()


def test_cost_aggregation(client: TestClient) -> None:
    client.post(
        "/api/v1/events",
        json=make_event(
            event_id="evt_c1",
            estimated_cost_usd=0.0041,
            event_type=EventType.ACTION,
            data={"tool": "reservation_api", "operation": "GET reservation"},
        ).model_dump(mode="json"),
    )
    client.post(
        "/api/v1/events",
        json=make_event(
            event_id="evt_c2",
            estimated_cost_usd=0.001,
            event_type=EventType.LLM_CALL,
            step_id="step_002",
            sequence=2,
            data={"model": "mock-llm"},
        ).model_dump(mode="json"),
    )
    run = client.get("/api/v1/runs/run_test").json()
    assert abs(run["estimated_cost_usd"] - 0.0051) < 1e-9
    metrics = client.get("/api/v1/metrics/summary").json()
    assert metrics["estimated_cost_usd_sum"] is not None


def test_explanation_grounded_and_insufficient(client: TestClient) -> None:
    t0 = utcnow()
    events = [
        make_event(
            event_id="e_goal",
            event_type=EventType.USER_GOAL,
            step_id="s1",
            sequence=1,
            timestamp=t0,
            data={"goal": "Change reservation"},
            run_id="run_A2938",
        ),
        make_event(
            event_id="e_dec",
            event_type=EventType.DECISION,
            step_id="s2",
            sequence=2,
            timestamp=t0.replace(microsecond=0) + timedelta(seconds=1),
            data={
                "summary": "Need current reservation details",
                "reason": "Current reservation details are required before modification",
            },
            run_id="run_A2938",
        ),
        make_event(
            event_id="e_tools",
            event_type=EventType.TOOLS_CONSIDERED,
            step_id="s3",
            sequence=3,
            timestamp=t0 + timedelta(seconds=2),
            data={
                "tools": [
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
            },
            run_id="run_A2938",
        ),
        make_event(
            event_id="e_sel",
            event_type=EventType.TOOL_SELECTED,
            step_id="s4",
            sequence=4,
            timestamp=t0 + timedelta(seconds=3),
            data={
                "tool": "reservation_api",
                "reason": "Provides authoritative reservation data",
            },
            run_id="run_A2938",
        ),
        make_event(
            event_id="e_perm",
            event_type=EventType.PERMISSION_CHECK,
            step_id="s5",
            sequence=5,
            timestamp=t0 + timedelta(seconds=4),
            data={
                "permission": "reservation.read",
                "resource": "reservation",
                "decision": "allowed",
                "policy": "travel-agent-policy",
                "policy_version": "3",
            },
            run_id="run_A2938",
        ),
        make_event(
            event_id="e_act",
            event_type=EventType.ACTION,
            step_id="s6",
            sequence=6,
            timestamp=t0 + timedelta(seconds=5),
            duration_ms=824,
            estimated_cost_usd=0.0041,
            data={
                "tool": "reservation_api",
                "operation": "GET reservation",
                "capture_policy": "METADATA_ONLY",
            },
            run_id="run_A2938",
        ),
    ]
    for ev in events:
        assert client.post("/api/v1/events", json=ev.model_dump(mode="json")).status_code == 200

    expl = client.get("/api/v1/runs/run_A2938/steps/s6/explanation").json()
    assert expl["explanation"]["kind"] == "derived"
    assert "reservation_api" in expl["question"]
    assert "required before modification" in expl["explanation"]["text"]
    assert any(e.get("step") == "tools_considered" for e in expl["evidence"])

    lone = make_event(
        event_id="e_lone",
        run_id="run_empty",
        event_type=EventType.ACTION,
        step_id="only_action",
        data={"tool": "search", "operation": "GET"},
    )
    client.post("/api/v1/events", json=lone.model_dump(mode="json"))
    insufficient = client.get("/api/v1/runs/run_empty/steps/only_action/explanation").json()
    assert insufficient["explanation"]["kind"] == "insufficient"
    assert "Insufficient recorded evidence" in insufficient["explanation"]["text"]


def test_explanation_does_not_invent_reason(client: TestClient) -> None:
    event = make_event(
        event_id="e_sel_only",
        run_id="run_no_reason",
        event_type=EventType.TOOL_SELECTED,
        data={"tool": "reservation_api"},
    )
    client.post("/api/v1/events", json=event.model_dump(mode="json"))
    expl = client.get("/api/v1/runs/run_no_reason/steps/step_001/explanation").json()
    assert expl["explanation"]["kind"] == "insufficient"
    assert "before modification" not in expl["explanation"]["text"].lower()


def test_filters_and_catalog(client: TestClient) -> None:
    client.post(
        "/api/v1/events",
        json=make_event(
            event_id="e_filt",
            run_id="run_filter",
            event_type=EventType.ACTION,
            session_id="sess_1",
            data={"tool": "reservation_api", "operation": "GET"},
        ).model_dump(mode="json"),
    )
    listed = client.get(
        "/api/v1/runs", params={"agent": "travel-agent", "tool": "reservation_api", "session": "sess_1"}
    )
    # query param is session_id in API - use session_id
    listed = client.get(
        "/api/v1/runs",
        params={"agent": "travel-agent", "tool": "reservation_api", "session_id": "sess_1"},
    )
    assert listed.status_code == 200
    ids = [r["run_id"] for r in listed.json()["runs"]]
    assert "run_filter" in ids
    assert "reservation_api" in client.get("/api/v1/tools").json()["tools"]
    assert "travel-agent" in client.get("/api/v1/agents").json()["agents"]


def test_parent_run_stored(client: TestClient) -> None:
    event = make_event(
        event_id="e_child",
        run_id="run_child",
        parent_run_id="run_parent",
        data={"summary": "child"},
    )
    client.post("/api/v1/events", json=event.model_dump(mode="json"))
    run = client.get("/api/v1/runs/run_child").json()
    assert run["parent_run_id"] == "run_parent"


def test_retention(client: TestClient) -> None:
    client.post(
        "/api/v1/events",
        json=make_event(event_id="e_old", data={"summary": "old"}).model_dump(mode="json"),
    )
    engine = get_engine()
    with Session(engine) as session:
        row = session.get(EventRow, "e_old")
        assert row is not None
        row.ingested_at = utcnow() - timedelta(days=40)
        session.commit()
        stats = retain(session, retention_days=30)
        session.commit()
        assert stats["events_deleted"] >= 1
        assert session.get(EventRow, "e_old") is None
