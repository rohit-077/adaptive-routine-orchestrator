"""GET/POST/PATCH/DELETE /api/v1/constraints.

Spec: api_contract.md §3 + data_model.md §1.3.

`hard=True` requires `confirmed_hard: true` body flag (api_contract.md §3 —
guardrail against accidental over-constraining).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/constraints", tags=["constraints"])


class ConstraintIn(BaseModel):
    kind: str
    spec: dict[str, Any]
    hard: bool = False
    confirmed_hard: bool = False


class ConstraintPatch(BaseModel):
    kind: str | None = None
    spec: dict[str, Any] | None = None
    hard: bool | None = None
    confirmed_hard: bool = False


class ConstraintOut(BaseModel):
    id: str
    user_id: str
    kind: str
    spec: dict[str, Any]
    hard: bool
    source: str
    created_at: str | None
    deleted_at: str | None


def _serialise(c: models.Constraint) -> ConstraintOut:
    return ConstraintOut(
        id=str(c.id),
        user_id=str(c.user_id),
        kind=c.kind,
        spec=dict(c.spec or {}),
        hard=bool(c.hard),
        source=c.source,
        created_at=c.created_at.isoformat() if c.created_at else None,
        deleted_at=c.deleted_at.isoformat() if c.deleted_at else None,
    )


@router.get("", response_model=list[ConstraintOut])
def list_constraints(
    include_deleted: bool = Query(default=False),
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> list[ConstraintOut]:
    stmt = select(models.Constraint).where(models.Constraint.user_id == user_id)
    if not include_deleted:
        stmt = stmt.where(models.Constraint.deleted_at.is_(None))
    stmt = stmt.order_by(models.Constraint.created_at)
    return [_serialise(c) for c in s.execute(stmt).scalars().all()]


@router.post("", response_model=ConstraintOut, status_code=status.HTTP_201_CREATED)
def create_constraint(
    payload: ConstraintIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> ConstraintOut:
    if s.get(models.User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.hard and not payload.confirmed_hard:
        raise HTTPException(
            status_code=422,
            detail="Hard constraints require `confirmed_hard: true`.",
        )
    c = models.Constraint(
        user_id=user_id,
        kind=payload.kind,
        spec=payload.spec,
        hard=bool(payload.hard),
        source="user",
    )
    s.add(c)
    s.commit()
    s.refresh(c)
    return _serialise(c)


@router.patch("/{constraint_id}", response_model=ConstraintOut)
def update_constraint(
    constraint_id: UUID,
    payload: ConstraintPatch,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> ConstraintOut:
    c = s.get(models.Constraint, constraint_id)
    if c is None or c.user_id != user_id or c.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Constraint not found")
    if payload.hard is True and not c.hard and not payload.confirmed_hard:
        raise HTTPException(
            status_code=422,
            detail="Promoting to hard requires `confirmed_hard: true`.",
        )
    for k in ("kind", "spec", "hard"):
        v = getattr(payload, k)
        if v is not None:
            setattr(c, k, v)
    s.commit()
    s.refresh(c)
    return _serialise(c)


@router.delete("/{constraint_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_constraint(
    constraint_id: UUID,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> None:
    c = s.get(models.Constraint, constraint_id)
    if c is None or c.user_id != user_id or c.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Constraint not found")
    c.deleted_at = datetime.now(UTC)
    s.commit()


__all__ = ["router"]
