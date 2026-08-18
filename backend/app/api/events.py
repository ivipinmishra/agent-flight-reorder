from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.envelope import BatchIngestRequest, EventEnvelope
from app.ingestion.service import DuplicateEventConflict, ingest_event
from app.storage.db import get_session

router = APIRouter()


@router.post("/api/v1/events")
def post_event(envelope: EventEnvelope, session: Session = Depends(get_session)) -> dict[str, object]:
    try:
        return ingest_event(session, envelope, get_settings())
    except DuplicateEventConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/api/v1/events/batch")
def post_events_batch(
    body: BatchIngestRequest, session: Session = Depends(get_session)
) -> dict[str, object]:
    settings = get_settings()
    if len(body.events) > settings.max_batch_size:
        raise HTTPException(
            status_code=413,
            detail=f"batch exceeds max size {settings.max_batch_size}",
        )
    results: list[dict[str, object]] = []
    for envelope in body.events:
        try:
            results.append(ingest_event(session, envelope, settings))
        except DuplicateEventConflict as exc:
            results.append({"status": "conflict", "event_id": exc.event_id, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001 - per-item isolation
            results.append(
                {
                    "status": "rejected",
                    "event_id": envelope.event_id,
                    "error": str(exc),
                }
            )
    return {"results": results}
