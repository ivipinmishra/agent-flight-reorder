from datetime import UTC, datetime

from app.domain.enums import EventType
from fastapi.testclient import TestClient

from tests.conftest import make_event


def test_same_timestamp_uses_sequence(client: TestClient) -> None:
    ts = datetime.now(UTC)
    for seq, step_id, et, data in [
        (2, "b", EventType.DECISION, {"summary": "second"}),
        (1, "a", EventType.USER_GOAL, {"goal": "first"}),
    ]:
        client.post(
            "/api/v1/events",
            json=make_event(
                event_id=f"evt_{step_id}",
                step_id=step_id,
                sequence=seq,
                timestamp=ts,
                event_type=et,
                data=data,
            ).model_dump(mode="json"),
        )
    types = [s["step_type"] for s in client.get("/api/v1/runs/run_test/timeline").json()["steps"]]
    assert types == ["USER_GOAL", "DECISION"]
