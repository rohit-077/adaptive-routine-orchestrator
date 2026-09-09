"""POST /api/v1/onboarding — single-shot onboarding submission.

Spec: docs/architecture/api_contract.md §2.

Idempotent per user: re-submitting replaces the user's onboarding state.
Writes (in one transaction):
  - users        — upsert with tz/wake_time/sleep_window/domains/difficulty
  - goals        — replace (soft-delete prior, insert fresh from goals_freetext)
  - constraints  — replace (soft-delete prior, insert from reality + domain defaults)
  - calendar_events — insert manual fixed_commitments
  - user_metrics — first row when bodyweight_kg / calorie_target supplied

Returns the committed profile; `preview_plan` is null in this slice — the
preview-generation flow is a follow-up that calls `run_negotiation` and
returns a plan with `status="preview"`.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from datetime import date as date_cls
from datetime import time as time_cls
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models
from ..seed import load_templates
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(tags=["onboarding"])


# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------

DomainId = Literal["fitness", "diet", "learning", "sleep", "career", "mental"]
DifficultyLevel = Literal["easy", "medium", "hard"]


class _WorkHours(BaseModel):
    start: str
    end: str
    # Kept for backwards-compat with older clients; ignored on persist.
    travel_minutes: int | None = None
    model_config = {"extra": "ignore"}


class _FixedCommitment(BaseModel):
    label: str
    rrule: str | None = None
    start: str
    end: str


class _Reality(BaseModel):
    wake_time: str
    work_hours: _WorkHours | None = None
    ideal_weight_kg: float | None = None
    preferred_workout_bucket: str | None = None
    budget_monthly: float | None = None
    bodyweight_kg: float | None = None
    calorie_target: int | None = None
    fixed_commitments: list[_FixedCommitment] = Field(default_factory=list)


class _PastBehavior(BaseModel):
    breakers: list[str] = Field(default_factory=list)
    peak_times: list[str] = Field(default_factory=list)
    tried_before: str | None = None


class OnboardingIn(BaseModel):
    domains: list[DomainId]
    difficulty: dict[DomainId, DifficultyLevel] = Field(default_factory=dict)
    reality: _Reality
    past_behavior: _PastBehavior = Field(default_factory=_PastBehavior)
    goals_freetext: dict[DomainId, str] = Field(default_factory=dict)

    @field_validator("domains")
    @classmethod
    def _nonempty_unique(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("domains must contain at least one entry")
        if len(set(v)) != len(v):
            raise ValueError("domains must be unique")
        return v


class _GoalOut(BaseModel):
    id: str
    domain: str
    title: str
    horizon: str
    priority: int


class _ConstraintOut(BaseModel):
    id: str
    kind: str
    spec: dict[str, Any]
    hard: bool


class OnboardingOut(BaseModel):
    user_id: str
    domains: list[str]
    goals: list[_GoalOut]
    constraints: list[_ConstraintOut]
    preview_plan: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


def _parse_hhmm(s: str) -> time_cls:
    h, m = s.split(":", 1)
    return time_cls(int(h), int(m))


def _normalise_difficulty(domains: list[str], picked: dict[str, str]) -> dict[str, str]:
    """Subset check + default to "medium" per §2."""
    extras = set(picked) - set(domains)
    if extras:
        raise ValueError(f"difficulty keys not in domains: {sorted(extras)}")
    return {d: picked.get(d, "medium") for d in domains}


@router.post(
    "/onboarding",
    response_model=OnboardingOut,
    status_code=status.HTTP_201_CREATED,
    summary="Submit onboarding (idempotent per user)",
)
def submit_onboarding(
    payload: OnboardingIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> OnboardingOut:
    templates = load_templates()  # validated; fail-fast on corrupted YAML
    difficulty = _normalise_difficulty(payload.domains, dict(payload.difficulty))
    wake = _parse_hhmm(payload.reality.wake_time)

    # 1. users — upsert (flush so child FKs see the row in this txn)
    user = s.get(models.User, user_id)
    if user is None:
        user = models.User(
            id=user_id,
            tz="UTC",  # tz capture is in onboarding screen 1.5; default UTC for now
            wake_time=wake,
            domains=list(payload.domains),
            difficulty=difficulty,
            onboarding_done=True,
        )
        s.add(user)
    else:
        user.wake_time = wake
        user.domains = list(payload.domains)
        user.difficulty = difficulty
        user.onboarding_done = True
    s.flush()

    # 2. goals — soft-delete prior, insert fresh from goals_freetext
    now = datetime.now(UTC)
    prior_goals = (
        s.execute(
            select(models.Goal).where(
                models.Goal.user_id == user_id,
                models.Goal.deleted_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for g in prior_goals:
        g.deleted_at = now
        g.active = False

    new_goals: list[models.Goal] = []
    for d in payload.domains:
        tmpl = templates[d]
        title = (payload.goals_freetext or {}).get(d) or tmpl.default_goal.title
        g = models.Goal(
            user_id=user_id,
            domain=d,
            title=title,
            horizon=tmpl.default_goal.horizon,
            priority=tmpl.default_goal.priority_default,
            success_metric=tmpl.default_goal.success_metric,
            active=True,
        )
        s.add(g)
        new_goals.append(g)

    # 3. constraints — soft-delete prior, insert defaults from each domain
    #    template + budget/calendar from reality. The structural sleep block
    #    is anchored to wake_time → window_end is wake; window_start = wake-7h.
    prior_cons = (
        s.execute(
            select(models.Constraint).where(
                models.Constraint.user_id == user_id,
                models.Constraint.deleted_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for c in prior_cons:
        c.deleted_at = now

    new_cons: list[models.Constraint] = []
    for d in payload.domains:
        for dc in templates[d].default_constraints:
            spec = dict(dc.spec or {})
            if d == "sleep" and dc.kind == "sleep":
                spec["window_end"] = payload.reality.wake_time
            if d == "diet" and dc.kind == "budget" and payload.reality.budget_monthly is not None:
                spec["monthly_limit"] = payload.reality.budget_monthly
            c = models.Constraint(
                user_id=user_id,
                kind=dc.kind,
                spec=spec,
                hard=bool(dc.hard),
                source="onboarding",
            )
            s.add(c)
            new_cons.append(c)

    # 3a-1. ideal_weight — stored as a soft constraint so future scoring +
    #       calorie-target derivations have a stable source. Not used as a
    #       schedule rule; the diet scoring layer reads it.
    if payload.reality.ideal_weight_kg is not None:
        s.add(
            models.Constraint(
                user_id=user_id,
                kind="ideal_weight",
                spec={"kg": float(payload.reality.ideal_weight_kg)},
                hard=False,
                source="onboarding",
            )
        )

    # 3a. work_hours — persist as a hard constraint so Planner can read it.
    #     Default to Mon-Fri (ISO weekday indices 0..4). Hours are stored
    #     as "HH:MM" strings; planner converts to plan_date local times.
    if payload.reality.work_hours is not None:
        wh = payload.reality.work_hours
        c = models.Constraint(
            user_id=user_id,
            kind="work_hours",
            spec={"start": wh.start, "end": wh.end, "days": [0, 1, 2, 3, 4]},
            hard=True,
            source="onboarding",
        )
        s.add(c)
        new_cons.append(c)

    # 4. calendar_events — manual fixed commitments. The Planner only reads
    #    events for plan_date (one day at a time), so a weekly commitment must
    #    be materialised on every matching weekday in the lookahead window.
    #    Expand each BYDAY=... rrule across the next 28 days.
    _BYDAY = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}  # noqa: N806
    # Commitments are entered as wall-clock times in the user's local zone.
    # Store them as UTC datetimes anchored to the user's tz, so the frontend's
    # local rendering reproduces the original HH:MM.
    try:
        user_tz = ZoneInfo(user.tz or "Asia/Kolkata")
    except Exception:  # noqa: BLE001
        user_tz = ZoneInfo("Asia/Kolkata")
    today_local = datetime.now(user_tz).date()
    LOOKAHEAD_DAYS = 28  # noqa: N806
    for fc in payload.reality.fixed_commitments:
        try:
            sh, sm = (int(x) for x in fc.start.split(":"))
            eh, em = (int(x) for x in fc.end.split(":"))
        except ValueError:
            log.warning("onboarding: bad time on fixed_commitment %r — skipped", fc.label)
            continue
        # Parse weekday list from rrule. If absent, fall back to "today only".
        weekdays: list[int] = []
        if fc.rrule and "BYDAY=" in fc.rrule:
            try:
                tail = fc.rrule.split("BYDAY=", 1)[1].split(";", 1)[0]
                weekdays = [_BYDAY[t.strip()] for t in tail.split(",") if t.strip() in _BYDAY]
            except Exception:  # noqa: BLE001
                weekdays = []
        if not weekdays:
            weekdays = [today_local.weekday()]
        for offset in range(LOOKAHEAD_DAYS):
            day = today_local + timedelta(days=offset)
            if day.weekday() not in weekdays:
                continue
            starts_local = datetime.combine(day, time_cls(sh, sm), tzinfo=user_tz)
            ends_local = datetime.combine(day, time_cls(eh, em), tzinfo=user_tz)
            if ends_local <= starts_local:
                ends_local = starts_local + timedelta(hours=1)
            s.add(
                models.CalendarEvent(
                    user_id=user_id,
                    title=fc.label,
                    starts_at=starts_local.astimezone(UTC),
                    ends_at=ends_local.astimezone(UTC),
                    source="onboarding",
                )
            )

    # 5. user_metrics — first row if bodyweight or calorie_target supplied
    if payload.reality.bodyweight_kg is not None or payload.reality.calorie_target is not None:
        s.add(
            models.UserMetric(
                user_id=user_id,
                effective_date=date_cls.today(),
                bodyweight_kg=payload.reality.bodyweight_kg,
                calorie_target=payload.reality.calorie_target,
                source="user",
            )
        )

    s.flush()
    s.commit()
    log.info(
        "onboarding: user=%s domains=%d goals=%d constraints=%d",
        user_id,
        len(payload.domains),
        len(new_goals),
        len(new_cons),
    )

    preview_plan_dict = _generate_preview_plan(s, user)

    return OnboardingOut(
        user_id=str(user_id),
        domains=list(payload.domains),
        goals=[
            _GoalOut(
                id=str(g.id),
                domain=g.domain,
                title=g.title,
                horizon=g.horizon,
                priority=g.priority,
            )
            for g in new_goals
        ],
        constraints=[
            _ConstraintOut(
                id=str(c.id),
                kind=c.kind,
                spec=dict(c.spec or {}),
                hard=bool(c.hard),
            )
            for c in new_cons
        ],
        preview_plan=preview_plan_dict,
    )


def _generate_preview_plan(s: Session, user: models.User) -> dict[str, Any] | None:
    """Run the negotiation flow once and persist a plan row with status='preview'.

    Failures here must NOT fail onboarding — the user has already been committed.
    Return None on any error; UI will fall back to generating from /today.
    """
    from ..graph.negotiation import run_negotiation
    from ..services.persistence import _load_planner_inputs, _rules_catalogue_version

    plan_date = date_cls.today()
    try:
        inputs = _load_planner_inputs(s, user, plan_date)
        inputs.pop("prior_plan", None)  # Hint not yet wired into run_negotiation signature.
        result = run_negotiation(**inputs)
    except Exception as exc:  # noqa: BLE001
        log.exception("onboarding preview: negotiation failed user=%s: %s", user.id, exc)
        return None

    plan = result.get("plan")
    if plan is None:
        log.warning("onboarding preview: planner returned no plan for user=%s", user.id)
        return None

    snapshot = result.get("scoring_snapshot") or {}
    blocks_json = [
        b.model_dump(mode="json") if hasattr(b, "model_dump") else b for b in plan.blocks
    ]
    decisions_json = [
        d.model_dump(mode="json") if hasattr(d, "model_dump") else d for d in (plan.decisions or [])
    ]

    try:
        preview = models.Plan(
            user_id=user.id,
            plan_date=plan_date,
            status="preview",
            blocks=blocks_json,
            decisions=decisions_json,
            iterations=int(result.get("turn", 0)),
            plan_version=snapshot.get("plan_version") or _rules_catalogue_version(),
            scoring=snapshot or None,
        )
        s.add(preview)
        s.flush()
        s.commit()
    except Exception as exc:  # noqa: BLE001
        s.rollback()
        log.exception("onboarding preview: persist failed user=%s: %s", user.id, exc)
        return None

    return {
        "plan_id": str(preview.id),
        "horizon": "day",
        "date": plan_date.isoformat(),
        "blocks": blocks_json,
        "decisions": decisions_json,
        "tip_of_the_day": None,
        "weekly_pressure": {},
        "dynamic_state": None,
        "paused": False,
        "supersedes": None,
    }


__all__ = ["router"]
