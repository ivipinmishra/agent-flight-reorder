from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.storage.models import EventRow, RunRow, StepRow


def retain(session: Session, retention_days: int | None = None) -> dict[str, int]:
    settings = get_settings()
    days = settings.retention_days if retention_days is None else retention_days
    if days <= 0:
        return {"events_deleted": 0, "steps_deleted": 0, "runs_deleted": 0}

    cutoff = datetime.now(UTC) - timedelta(days=days)
    event_result = session.execute(delete(EventRow).where(EventRow.ingested_at < cutoff))
    remaining_runs = set(session.scalars(select(EventRow.run_id).distinct()).all())
    step_result = session.execute(delete(StepRow).where(StepRow.run_id.not_in(remaining_runs)))
    run_result = session.execute(delete(RunRow).where(RunRow.run_id.not_in(remaining_runs)))
    return {
        "events_deleted": int(getattr(event_result, "rowcount", 0) or 0),
        "steps_deleted": int(getattr(step_result, "rowcount", 0) or 0),
        "runs_deleted": int(getattr(run_result, "rowcount", 0) or 0),
    }


def main() -> None:
    from sqlalchemy.orm import Session

    from app.storage.db import get_engine, init_db

    engine = get_engine()
    init_db(engine)
    with Session(engine) as session:
        stats = retain(session)
        session.commit()
        print(stats)


if __name__ == "__main__":
    main()
