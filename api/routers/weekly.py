"""GET /api/v1/weekly/review + POST /api/v1/weekly/strategy.

Spec: api_contract.md §7.

The review aggregates `plans.scoring` and `weekly_penalty_rollup` for the
ISO-week. Strategy is stored as a prior on the user record (domain stub for
MVP — keyed in user.difficulty so planner can read it).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from datetime import date as date_cls
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/weekly", tags=["weekly"])

Strategy = Literal["push", "consistent", "reduce"]


def _iso_week_bounds(week: str) -> tuple[date_cls, date_cls]:
    """Return [monday, sunday] dates for an ISO week string like '2026-W17'."""
    try:
        year_s, w_s = week.split("-W", 1)
        year = int(year_s)
        wk = int(w_s)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"week must be ISO 'YYYY-Www': {exc}") from exc
    monday = date_cls.fromisocalendar(year, wk, 1)
    sunday = monday + timedelta(days=6)
    return monday, sunday


def _current_iso_week() -> str:
    y, w, _ = date_cls.today().isocalendar()
    return f"{y}-W{w:02d}"


@router.get("/review", response_model=dict[str, Any])
def get_review(
    week: str | None = Query(default=None),
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    week = week or _current_iso_week()
    monday, sunday = _iso_week_bounds(week)

    plans = (
        s.execute(
            select(models.Plan).where(
                models.Plan.user_id == user_id,
                models.Plan.plan_date >= monday,
                models.Plan.plan_date <= sunday,
                models.Plan.status.in_(("accepted", "superseded")),
            )
        )
        .scalars()
        .all()
    )

    # Adherence: completions vs tasks within the week
    tasks = (
        s.execute(
            select(models.Task).where(
                models.Task.user_id == user_id,
                models.Task.starts_at >= datetime.combine(monday, datetime.min.time(), tzinfo=UTC),
                models.Task.starts_at
                < datetime.combine(sunday + timedelta(days=1), datetime.min.time(), tzinfo=UTC),
            )
        )
        .scalars()
        .all()
    )
    total = len(tasks)
    done = sum(1 for t in tasks if t.status == "done")
    adherence = (done / total) if total else 0.0

    # Penalty rollup
    by_domain: dict[str, float] = {}
    rewards_total = 0.0
    net_total = 0.0
    top_violations: dict[str, dict[str, Any]] = {}
    for p in plans:
        sc = p.scoring or {}
        for d, v in (sc.get("by_domain") or {}).items():
            by_domain[d] = by_domain.get(d, 0.0) + float(v)
        rewards_total += float(sc.get("rewards_total") or 0.0)
        net_total += float(sc.get("net_penalty") or 0.0)
        for v in sc.get("violations") or []:
            rid = v.get("rule_id")
            if not rid:
                continue
            agg = top_violations.setdefault(rid, {"rule_id": rid, "count": 0, "sev_sum": 0.0})
            agg["count"] += 1
            agg["sev_sum"] += float(v.get("severity") or 0.0)

    # Domain trends vs prior ISO week: compare net penalty by_domain.
    # Arrow points the direction of *improvement* — "up" means less penalty
    # than last week (better), "down" means worse. Magnitude band: ±10% is flat.
    prior_monday = monday - timedelta(days=7)
    prior_sunday = sunday - timedelta(days=7)
    prior_plans = (
        s.execute(
            select(models.Plan).where(
                models.Plan.user_id == user_id,
                models.Plan.plan_date >= prior_monday,
                models.Plan.plan_date <= prior_sunday,
                models.Plan.status.in_(("accepted", "superseded")),
            )
        )
        .scalars()
        .all()
    )
    prior_by_domain: dict[str, float] = {}
    for p in prior_plans:
        for d, v in ((p.scoring or {}).get("by_domain") or {}).items():
            prior_by_domain[d] = prior_by_domain.get(d, 0.0) + float(v)

    domain_trends: dict[str, str] = {}
    for d in set(by_domain) | set(prior_by_domain):
        cur = by_domain.get(d, 0.0)
        prev = prior_by_domain.get(d, 0.0)
        if prev == 0.0 and cur == 0.0:
            domain_trends[d] = "flat"
            continue
        if prev == 0.0:
            domain_trends[d] = "down"  # we have penalty now where there was none
            continue
        delta = (cur - prev) / abs(prev)
        if delta < -0.10:
            domain_trends[d] = "up"  # less penalty → improved
        elif delta > 0.10:
            domain_trends[d] = "down"  # more penalty → regressed
        else:
            domain_trends[d] = "flat"

    weekly_extra: dict[str, float] = {}
    rollups = (
        s.execute(
            select(models.WeeklyPenaltyRollup).where(
                models.WeeklyPenaltyRollup.user_id == user_id,
                models.WeeklyPenaltyRollup.iso_week == week,
            )
        )
        .scalars()
        .all()
    )
    for r in rollups:
        weekly_extra[r.domain] = float(r.extra_penalty)

    top = sorted(top_violations.values(), key=lambda x: x["count"], reverse=True)[:5]
    for t in top:
        t["avg_severity"] = round(t["sev_sum"] / max(t["count"], 1), 2)
        del t["sev_sum"]

    patterns = (
        s.execute(
            select(models.DomainPattern)
            .where(
                models.DomainPattern.user_id == user_id,
            )
            .order_by(models.DomainPattern.weight.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )

    return {
        "week": week,
        "metrics": {
            "adherence": round(adherence, 2),
            "domain_trends": domain_trends,
        },
        "penalty_summary": {
            "net_penalty_total": round(net_total, 2),
            "by_domain": {d: round(v, 2) for d, v in by_domain.items()},
            "rewards_total": round(rewards_total, 2),
            "weekly_extra": weekly_extra,
            "top_violations": top,
            "difficulty_changes": [],
        },
        "key_patterns": [p.body for p in patterns],
        "strategy_options": ["push", "consistent", "reduce"],
    }


class StrategyIn(BaseModel):
    week: str
    choice: Strategy


@router.post("/strategy", status_code=status.HTTP_200_OK)
def set_strategy(
    payload: StrategyIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    user = s.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    # Folded into difficulty JSON under a reserved key so planner can read
    # without a schema change. Replace with a typed column when promoted.
    diff = dict(user.difficulty or {})
    diff["_strategy"] = {"week": payload.week, "choice": payload.choice}
    user.difficulty = diff
    s.commit()
    return {"week": payload.week, "choice": payload.choice}


__all__ = ["router"]
