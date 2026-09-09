"""GET/POST/PATCH/DELETE /api/v1/goals.

Spec: api_contract.md §3 + data_model.md §1.2.

Soft-delete via `deleted_at`. List excludes soft-deleted by default; pass
`?include_deleted=true` to see them.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/goals", tags=["goals"])

Horizon = Literal["day", "week", "month", "quarter"]


class GoalIn(BaseModel):
    domain: str
    title: str
    horizon: Horizon
    priority: int = Field(ge=1, le=5)
    success_metric: str | None = None


class GoalPatch(BaseModel):
    title: str | None = None
    horizon: Horizon | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    success_metric: str | None = None
    active: bool | None = None


class GoalOut(BaseModel):
    id: str
    user_id: str
    domain: str
    title: str
    horizon: str
    priority: int
    success_metric: str | None
    active: bool
    created_at: str | None
    deleted_at: str | None


def _serialise(g: models.Goal) -> GoalOut:
    return GoalOut(
        id=str(g.id),
        user_id=str(g.user_id),
        domain=g.domain,
        title=g.title,
        horizon=g.horizon,
        priority=g.priority,
        success_metric=g.success_metric,
        active=bool(g.active),
        created_at=g.created_at.isoformat() if g.created_at else None,
        deleted_at=g.deleted_at.isoformat() if g.deleted_at else None,
    )


@router.get("", response_model=list[GoalOut])
def list_goals(
    include_deleted: bool = Query(default=False),
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> list[GoalOut]:
    stmt = select(models.Goal).where(models.Goal.user_id == user_id)
    if not include_deleted:
        stmt = stmt.where(models.Goal.deleted_at.is_(None))
    stmt = stmt.order_by(models.Goal.created_at)
    rows = s.execute(stmt).scalars().all()
    return [_serialise(g) for g in rows]


@router.post("", response_model=GoalOut, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> GoalOut:
    if s.get(models.User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    g = models.Goal(
        user_id=user_id,
        domain=payload.domain,
        title=payload.title,
        horizon=payload.horizon,
        priority=payload.priority,
        success_metric=payload.success_metric,
        active=True,
    )
    s.add(g)
    s.commit()
    s.refresh(g)
    return _serialise(g)


@router.patch("/{goal_id}", response_model=GoalOut)
def update_goal(
    goal_id: UUID,
    payload: GoalPatch,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> GoalOut:
    g = s.get(models.Goal, goal_id)
    if g is None or g.user_id != user_id or g.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Goal not found")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(g, k, v)
    s.commit()
    s.refresh(g)
    return _serialise(g)


@router.delete("/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(
    goal_id: UUID,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> None:
    g = s.get(models.Goal, goal_id)
    if g is None or g.user_id != user_id or g.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Goal not found")
    g.deleted_at = datetime.now(UTC)
    g.active = False
    s.commit()


__all__ = ["router"]
