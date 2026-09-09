"""GET/POST /api/v1/metrics — time-series body / target.

Spec: api_contract.md §3 + data_model.md §1.18.

POST creates a new dated row (never updates in place — that would silently
rewrite historical scores). Plan generation reads the most-recent row with
`effective_date <= plan_date`.
"""

from __future__ import annotations

import logging
from datetime import date as date_cls
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/metrics", tags=["metrics"])


class MetricIn(BaseModel):
    effective_date: date_cls
    bodyweight_kg: float | None = Field(default=None, gt=0, lt=500)
    calorie_target: int | None = Field(default=None, gt=0, lt=10000)


class MetricOut(BaseModel):
    id: str
    user_id: str
    effective_date: str
    bodyweight_kg: float | None
    calorie_target: int | None
    source: str


def _serialise(m: models.UserMetric) -> MetricOut:
    return MetricOut(
        id=str(m.id),
        user_id=str(m.user_id),
        effective_date=m.effective_date.isoformat(),
        bodyweight_kg=float(m.bodyweight_kg) if m.bodyweight_kg is not None else None,
        calorie_target=m.calorie_target,
        source=m.source,
    )


@router.get("", response_model=list[MetricOut])
def list_metrics(
    limit: int = Query(default=20, ge=1, le=200),
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> list[MetricOut]:
    rows = (
        s.execute(
            select(models.UserMetric)
            .where(
                models.UserMetric.user_id == user_id,
            )
            .order_by(desc(models.UserMetric.effective_date))
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [_serialise(m) for m in rows]


@router.post("", response_model=MetricOut, status_code=status.HTTP_201_CREATED)
def create_metric(
    payload: MetricIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> MetricOut:
    if s.get(models.User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.bodyweight_kg is None and payload.calorie_target is None:
        raise HTTPException(
            status_code=422,
            detail="At least one of bodyweight_kg or calorie_target is required.",
        )
    m = models.UserMetric(
        user_id=user_id,
        effective_date=payload.effective_date,
        bodyweight_kg=payload.bodyweight_kg,
        calorie_target=payload.calorie_target,
        source="user",
    )
    s.add(m)
    s.commit()
    s.refresh(m)
    return _serialise(m)


__all__ = ["router"]
