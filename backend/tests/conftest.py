from datetime import UTC, datetime

import pytest
from app.domain.enums import EventType
from app.domain.envelope import AgentRef, EventEnvelope, StepRef
from app.main import create_app
from app.storage.db import get_engine, init_db, reset_engine
from app.storage.models import Base
from fastapi.testclient import TestClient


def utcnow() -> datetime:
    return datetime.now(UTC)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    import os

    url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://flight:flight@127.0.0.1:5432/flight_recorder_test",
    )
    monkeypatch.setenv("DATABASE_URL", url)
    reset_engine()
    engine = get_engine()
    Base.metadata.drop_all(engine)
    init_db(engine)
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(engine)
    reset_engine()


def make_event(
    *,
    event_id: str,
    run_id: str = "run_test",
    event_type: EventType = EventType.DECISION,
    sequence: int = 1,
    step_id: str | None = "step_001",
    data: dict | None = None,
    timestamp: datetime | None = None,
    tenant_id: str | None = None,
    session_id: str | None = None,
    parent_run_id: str | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
    status: str | None = None,
    failure_kind: object | None = None,
    duration_ms: int | None = None,
    estimated_cost_usd: float | None = None,
    metadata: dict | None = None,
) -> EventEnvelope:
    step = None
    if step_id is not None and event_type not in {EventType.RUN_STARTED, EventType.RUN_COMPLETED}:
        step = StepRef(id=step_id, sequence=sequence)
    return EventEnvelope(
        event_id=event_id,
        run_id=run_id,
        timestamp=timestamp or utcnow(),
        event_type=event_type,
        agent=AgentRef(id="travel-agent", version="1.0"),
        step=step,
        data=data or {"summary": "Need current reservation details"},
        tenant_id=tenant_id,
        session_id=session_id,
        parent_run_id=parent_run_id,
        trace_id=trace_id,
        span_id=span_id,
        status=status,
        failure_kind=failure_kind,  # type: ignore[arg-type]
        duration_ms=duration_ms,
        estimated_cost_usd=estimated_cost_usd,
        metadata=metadata or {},
    )
