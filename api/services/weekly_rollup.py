"""Weekly streak-penalty rollup — scoring_system.md §7.

Per-domain "consecutive bad days" pressure that compounds across the week:

    weekly_extra_penalty[domain] = streak^1.3   if streak > 1 else 0

A "bad day" for domain D = the most recent committed plan for that
plan_date had at least one D-domain violation in `plans.scoring.breakdown`.
We walk back consecutive days from `cutoff_date` (default = today) until
we hit a day with no D-domain violation; that's the streak length.

This is rolled up nightly into `weekly_penalty_rollup` per data_model.md
§1.16, keyed on `(user_id, iso_week, domain)`. The Planner reads
`extra_penalty[domain]` at plan-generation time and folds it into the
domain's pressure (alongside dynamic_state multipliers).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from datetime import date as date_cls
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ..db import models
from ..db.session import SessionLocal
from ..scoring import rule_index

log = logging.getLogger(__name__)

# Domains that can accumulate streak pressure — matches §domain set.
_DOMAINS = ("fitness", "diet", "learning", "sleep", "career", "mental")

# Decay curve: scoring_system.md §7. Streak ≤ 1 → no extra; otherwise n^1.3.
_DECAY_EXP = 1.3


def _decay(n: int) -> float:
    if n <= 1:
        return 0.0
    return float(n) ** _DECAY_EXP


def _iso_week(d: date_cls) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _violations_by_domain(scoring: dict[str, Any] | None) -> set[str]:
    """Return the set of domains with at least one rule-tier violation in
    this plan's scoring snapshot.

    `breakdown` rows are written by snapshot.py with `rule_id`, `severity`,
    `penalty`, etc. — domain isn't on the row itself, so we resolve via the
    catalogue index. Preferences are excluded by snapshot.py already.
    """
    if not scoring:
        return set()
    breakdown = scoring.get("breakdown") or []
    if not breakdown:
        return set()
    idx = rule_index()
    domains: set[str] = set()
    for row in breakdown:
        rid = row.get("rule_id")
        if not rid:
            continue
        entry = idx.get(rid)
        if not entry:
            continue
        d = entry.get("domain")
        if d:
            domains.add(d)
    return domains


def _streak_for_domain(
    domain: str,
    plans_by_date: dict[date_cls, dict[str, Any] | None],
    walk_from: date_cls,
) -> tuple[int, date_cls | None]:
    """Walk back consecutively from `walk_from` while the day has a domain
    violation. Returns (streak_length, last_violation_date).

    A missing plan day breaks the streak (we don't penalise gaps the user
    didn't cause). The walk stops on the first non-violation day.
    """
    streak = 0
    last_date: date_cls | None = None
    cur = walk_from
    while True:
        scoring = plans_by_date.get(cur)
        if scoring is None:
            break
        if domain in _violations_by_domain(scoring):
            streak += 1
            if last_date is None:
                last_date = cur
            cur = cur - timedelta(days=1)
            continue
        break
    return streak, last_date


def compute_rollup_for_user(
    user_id: UUID,
    *,
    cutoff_date: date_cls | None = None,
    lookback_days: int = 14,
) -> dict[str, dict[str, Any]]:
    """Compute the rollup payload for one user. Returns a dict keyed by
    domain so callers can persist or inspect:

        { "sleep": {"streak": 3, "extra_penalty": 4.2,
                    "last_violation_date": date(...), "iso_week": "2026-W18"}, ... }

    Reads but does NOT write — `persist_rollup_for_user` does the upsert.
    """
    cutoff = cutoff_date or date_cls.today()
    earliest = cutoff - timedelta(days=lookback_days)

    plans_by_date: dict[date_cls, dict[str, Any] | None] = {}
    with SessionLocal() as s:
        rows = (
            s.execute(
                select(models.Plan)
                .where(
                    models.Plan.user_id == user_id,
                    models.Plan.plan_date >= earliest,
                    models.Plan.plan_date <= cutoff,
                    models.Plan.status.in_(("accepted", "superseded")),
                )
                .order_by(desc(models.Plan.plan_date), desc(models.Plan.created_at))
            )
            .scalars()
            .all()
        )
        # Most-recent committed plan per date wins (in case of supersedes chain).
        for p in rows:
            if p.plan_date not in plans_by_date:
                plans_by_date[p.plan_date] = p.scoring

    out: dict[str, dict[str, Any]] = {}
    for domain in _DOMAINS:
        streak, last = _streak_for_domain(domain, plans_by_date, cutoff)
        if streak == 0:
            continue
        out[domain] = {
            "streak": streak,
            "extra_penalty": round(_decay(streak), 2),
            "last_violation_date": last,
            "iso_week": _iso_week(last) if last else _iso_week(cutoff),
        }
    return out


def persist_rollup_for_user(
    user_id: UUID,
    *,
    cutoff_date: date_cls | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute + UPSERT this user's rollup rows. Returns the payload that
    was persisted (same shape as `compute_rollup_for_user`)."""
    payload = compute_rollup_for_user(user_id, cutoff_date=cutoff_date)
    if not payload:
        return payload
    now = datetime.now(UTC)
    with SessionLocal() as s:
        for domain, row in payload.items():
            stmt = (
                pg_insert(models.WeeklyPenaltyRollup)
                .values(
                    user_id=user_id,
                    iso_week=row["iso_week"],
                    domain=domain,
                    streak_violations=row["streak"],
                    extra_penalty=row["extra_penalty"],
                    last_violation_date=row["last_violation_date"],
                    updated_at=now,
                )
                .on_conflict_do_update(
                    index_elements=["user_id", "iso_week", "domain"],
                    set_={
                        "streak_violations": row["streak"],
                        "extra_penalty": row["extra_penalty"],
                        "last_violation_date": row["last_violation_date"],
                        "updated_at": now,
                    },
                )
            )
            s.execute(stmt)
        s.commit()
    log.info(
        "rollup: user=%s domains=%d (%s)",
        user_id,
        len(payload),
        ", ".join(f"{d}={r['streak']}→{r['extra_penalty']}" for d, r in payload.items()),
    )
    return payload


def rollup_tick(*, user_iter, cutoff_date: date_cls | None = None) -> None:
    """Scheduler entry point — run rollup for every active user.

    Failures on one user never abort the tick (per scheduler convention).
    """
    cutoff = cutoff_date or date_cls.today()
    log.info("rollup tick: cutoff=%s", cutoff)
    for uid in user_iter():
        try:
            persist_rollup_for_user(uid, cutoff_date=cutoff)
        except Exception as exc:  # noqa: BLE001
            log.exception("rollup failed for user=%s: %s", uid, exc)


__all__ = [
    "compute_rollup_for_user",
    "persist_rollup_for_user",
    "rollup_tick",
]
