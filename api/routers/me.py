"""GET/PATCH /api/v1/me + POST /api/v1/me/pause.

Spec: docs/architecture/api_contract.md §3.

Body metrics (bodyweight_kg / calorie_target) are intentionally NOT accepted
by PATCH /me — they're time-series. Use POST /metrics. This is a doc-level
invariant, not a paranoid choice; rewriting metrics in place would silently
rescore historical plans.
"""

from __future__ import annotations

import logging
from datetime import date as date_cls
from datetime import time as time_cls
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(tags=["profile"])

DifficultyLevel = Literal["easy", "medium", "hard"]
NotificationFrequency = Literal["low", "medium", "high"]


class MeOut(BaseModel):
    user_id: str
    email: str | None
    name: str | None
    domains: list[str]
    wake_time: str | None
    difficulty: dict[str, str]
    notification_frequency: str
    paused_until: str | None
    current_metrics: dict[str, Any] | None


class MePatch(BaseModel):
    name: str | None = None
    wake_time: str | None = None
    notification_frequency: NotificationFrequency | None = None
    difficulty: dict[str, DifficultyLevel] | None = None  # partial map


class PauseIn(BaseModel):
    paused_until: date_cls | None = Field(default=None)


def _serialise_user(s: Session, user: models.User) -> MeOut:
    metric = s.execute(
        select(models.UserMetric)
        .where(
            models.UserMetric.user_id == user.id,
        )
        .order_by(models.UserMetric.effective_date.desc())
        .limit(1)
    ).scalar_one_or_none()
    return MeOut(
        user_id=str(user.id),
        email=user.email,
        name=user.name,
        domains=list(user.domains or []),
        wake_time=user.wake_time.isoformat() if user.wake_time else None,
        difficulty=dict(user.difficulty or {}),
        notification_frequency=user.notification_frequency,
        paused_until=user.paused_until.isoformat() if user.paused_until else None,
        current_metrics=(
            {
                "effective_date": metric.effective_date.isoformat(),
                "bodyweight_kg": float(metric.bodyweight_kg)
                if metric.bodyweight_kg is not None
                else None,
                "calorie_target": metric.calorie_target,
            }
            if metric
            else None
        ),
    )


@router.get("/me", response_model=MeOut)
def get_me(
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> MeOut:
    user = s.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return _serialise_user(s, user)


@router.patch("/me", response_model=MeOut)
def patch_me(
    payload: MePatch,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> MeOut:
    user = s.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if payload.name is not None:
        trimmed = payload.name.strip()
        if len(trimmed) > 100:
            raise HTTPException(status_code=422, detail="name too long (max 100 chars)")
        user.name = trimmed or None
    if payload.wake_time is not None:
        try:
            h, m = payload.wake_time.split(":", 1)
            user.wake_time = time_cls(int(h), int(m))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"wake_time invalid: {exc}") from exc
    if payload.notification_frequency is not None:
        user.notification_frequency = payload.notification_frequency
    if payload.difficulty is not None:
        # Partial merge — only the changed domains. Subset check against
        # user.domains so a stray "cooking" key is rejected.
        existing = dict(user.difficulty or {})
        extras = set(payload.difficulty) - set(user.domains or [])
        if extras:
            raise HTTPException(
                status_code=422,
                detail=f"difficulty keys not in user domains: {sorted(extras)}",
            )
        existing.update(dict(payload.difficulty))
        user.difficulty = existing

    s.commit()
    s.refresh(user)
    return _serialise_user(s, user)


@router.post("/me/pause", response_model=dict[str, Any])
def post_pause(
    payload: PauseIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    user = s.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    user.paused_until = payload.paused_until
    s.commit()
    return {
        "paused_until": payload.paused_until.isoformat() if payload.paused_until else None,
    }


__all__ = ["router"]
