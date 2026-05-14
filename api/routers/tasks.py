"""POST /api/v1/tasks/{task_id}/log — 1-tap done/skip/partial.

Spec: api_contract.md §5.

Idempotent per (task_id, Idempotency-Key). Logging does NOT trigger replan;
nightly cycle / explicit /plans/generate handles that.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/tasks", tags=["tasks"])


class LogIn(BaseModel):
    outcome: Literal["done", "skipped", "partial"]
    note: str | None = None
    logged_at: datetime | None = None
    reason: str | None = None
    follow_up: str | None = None


@router.post(
    "/{task_id}/log",
    status_code=status.HTTP_201_CREATED,
)
def log_task(
    task_id: UUID,
    payload: LogIn,
    user_id: UUID = Depends(current_user_id),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    task = s.get(models.Task, task_id)
    if task is None or task.user_id != user_id:
        raise HTTPException(status_code=404, detail="Task not found")

    # Idempotency: a Completion already exists for (task_id, this user). The
    # contract says POSTs accept Idempotency-Key but we don't have a dedicated
    # table for that key — for tasks, the row identity is (task_id, user_id),
    # so re-posting the same outcome is a no-op (return existing). A different
    # outcome with the same key is a 409 (caller must use a new key).
    existing = s.execute(
        select(models.Completion).where(
            models.Completion.task_id == task_id,
            models.Completion.user_id == user_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        if idempotency_key and existing.status != payload.outcome:
            raise HTTPException(
                status_code=409,
                detail="Task already has a different completion; reissue with a new Idempotency-Key.",
            )
        return _serialise(existing)

    completion = models.Completion(
        task_id=task_id, user_id=user_id,
        status=payload.outcome,
        reason=payload.reason,
        follow_up=payload.follow_up,
        note=payload.note,
    )
    s.add(completion)

    # Mirror onto the task row for fast Today-screen reads.
    task.status = payload.outcome
    task.completed_at = payload.logged_at or datetime.now(timezone.utc)

    s.commit()
    s.refresh(completion)
    log.info("task_log: user=%s task=%s outcome=%s",
             user_id, task_id, payload.outcome)
    return _serialise(completion)


def _serialise(c: models.Completion) -> dict[str, Any]:
    return {
        "completion_id": str(c.id),
        "task_id": str(c.task_id),
        "status": c.status,
        "reason": c.reason,
        "follow_up": c.follow_up,
        "note": c.note,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


__all__ = ["router"]
