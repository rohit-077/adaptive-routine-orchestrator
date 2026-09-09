"""GET /api/v1/insights/latest, /insights, /patterns.

Spec: api_contract.md §6.

Insights are produced by the Reflection Agent's Mode B synthesis;
patterns are stored in `domain_patterns` (data_model.md §1.11). For now we
read them straight from Postgres — the synthesis-on-demand admin route is
elsewhere.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(tags=["insights"])


class InsightOut(BaseModel):
    id: str
    body: str
    suggestion: str | None
    domain: str | None
    confidence: float
    active: bool
    created_at: str | None
    expires_at: str | None


class PatternOut(BaseModel):
    id: str
    domain: str
    body: str
    weight: float
    created_at: str | None


def _serialise_insight(i: models.Insight) -> InsightOut:
    return InsightOut(
        id=str(i.id),
        body=i.body,
        suggestion=i.suggestion,
        domain=i.domain,
        confidence=float(i.confidence),
        active=bool(i.active),
        created_at=i.created_at.isoformat() if i.created_at else None,
        expires_at=i.expires_at.isoformat() if i.expires_at else None,
    )


@router.get("/insights/latest", response_model=InsightOut | None)
def get_latest_insight(
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> InsightOut | None:
    row = s.execute(
        select(models.Insight)
        .where(
            models.Insight.user_id == user_id,
            models.Insight.active.is_(True),
        )
        .order_by(desc(models.Insight.created_at))
        .limit(1)
    ).scalar_one_or_none()
    return _serialise_insight(row) if row else None


@router.get("/insights", response_model=dict[str, Any])
def list_insights(
    limit: int = Query(default=20, ge=1, le=200),
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    rows = (
        s.execute(
            select(models.Insight)
            .where(
                models.Insight.user_id == user_id,
                models.Insight.active.is_(True),
            )
            .order_by(desc(models.Insight.created_at))
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return {"items": [_serialise_insight(i) for i in rows]}


@router.get("/patterns", response_model=dict[str, Any])
def list_patterns(
    domain: str | None = Query(default=None),
    min_confidence: float = Query(default=0.0, ge=0.0, le=1.0),
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    stmt = select(models.DomainPattern).where(models.DomainPattern.user_id == user_id)
    if domain is not None:
        stmt = stmt.where(models.DomainPattern.domain == domain)
    if min_confidence > 0.0:
        stmt = stmt.where(models.DomainPattern.weight >= min_confidence)
    stmt = stmt.order_by(desc(models.DomainPattern.weight))
    rows = s.execute(stmt).scalars().all()

    cold_start = len(rows) == 0
    items = [
        PatternOut(
            id=str(p.id),
            domain=p.domain,
            body=p.body,
            weight=float(p.weight),
            created_at=p.created_at.isoformat() if p.created_at else None,
        )
        for p in rows
    ]
    return {"items": items, "cold_start": cold_start}


__all__ = ["router"]
