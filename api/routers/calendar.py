"""GET/POST /api/v1/calendar/events.

Spec: api_contract.md §3 + data_model.md §1.4.

For MVP this is the only path in (Google sync is post-MVP).
"""

from __future__ import annotations

import logging
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/calendar", tags=["calendar"])


class EventIn(BaseModel):
    title: str | None = None
    starts_at: datetime
    ends_at: datetime
    external_id: str | None = None


class EventOut(BaseModel):
    id: str
    user_id: str
    title: str | None
    starts_at: str
    ends_at: str
    source: str
    external_id: str | None
    created_at: str | None


def _serialise(e: models.CalendarEvent) -> EventOut:
    return EventOut(
        id=str(e.id),
        user_id=str(e.user_id),
        title=e.title,
        starts_at=e.starts_at.isoformat(),
        ends_at=e.ends_at.isoformat(),
        source=e.source,
        external_id=e.external_id,
        created_at=e.created_at.isoformat() if e.created_at else None,
    )


@router.get("/events", response_model=list[EventOut])
def list_events(
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> list[EventOut]:
    stmt = select(models.CalendarEvent).where(models.CalendarEvent.user_id == user_id)
    if start is not None:
        stmt = stmt.where(models.CalendarEvent.ends_at >= start)
    if end is not None:
        stmt = stmt.where(models.CalendarEvent.starts_at <= end)
    stmt = stmt.order_by(models.CalendarEvent.starts_at)
    return [_serialise(e) for e in s.execute(stmt).scalars().all()]


@router.post("/events", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(
    payload: EventIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> EventOut:
    if s.get(models.User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.ends_at <= payload.starts_at:
        raise HTTPException(status_code=422, detail="ends_at must be after starts_at")
    e = models.CalendarEvent(
        user_id=user_id,
        title=payload.title,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        external_id=payload.external_id,
        source="manual",
    )
    s.add(e)
    s.commit()
    s.refresh(e)
    return _serialise(e)


__all__ = ["router"]
