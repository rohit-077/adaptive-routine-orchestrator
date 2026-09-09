"""GET/POST /api/v1/plans/* — Today screen + plan details + manual replan.

Spec: docs/architecture/api_contract.md §4.

  - GET  /plans/today
  - GET  /plans/{plan_id}
  - GET  /plans/{plan_id}/negotiation
  - POST /plans/generate (manual replan via LangGraph)

POST /plans/{id}/modify and POST /plans/{id}/accept require richer LangGraph
wiring (block-level perturbation + alternative selection) and land in a
follow-up commit.
"""

from __future__ import annotations

import logging
import random
from datetime import UTC, timedelta
from datetime import date as date_cls
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import models
from ..rate_limit import limiter
from ..seed import load_templates
from ..services.redis_client import get_redis
from ..services.redis_client import key as redis_key
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/plans", tags=["plans"])

# Per-user budget on LLM-backed negotiation cycles, shared between
# /generate and /modify (both run the full 5-agent LangGraph loop — the
# cost driver is "how many cycles did this user trigger", not which
# endpoint). Separate from the IP-keyed slowapi limit on each route, which
# guards against a single client hammering the endpoint regardless of user.
_NEGOTIATION_LIMIT_PER_HOUR = 15
_NEGOTIATION_WINDOW_SECONDS = 3600


def _check_negotiation_throttle(user_id: UUID) -> None:
    r = get_redis()
    k = redis_key("throttle", "negotiation", str(user_id))
    current = r.incr(k)
    if current == 1:
        r.expire(k, _NEGOTIATION_WINDOW_SECONDS)
    if current > _NEGOTIATION_LIMIT_PER_HOUR:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "NEGOTIATION_RATE_LIMITED",
                "message": "Too many plan changes this hour — try again later.",
            },
        )


# ---------------------------------------------------------------------------
# Tip-of-the-day picker (domain_templates.md §13.1, simplified for slice).
# Full Execution-Agent algorithm with trigger filtering + tip_log dedup is
# in api/agents/execution.py once that's wired; here we honour 30-day dedup
# against tip_log and skip trigger-gated tips.
# ---------------------------------------------------------------------------


def _pick_tip_of_the_day(
    s: Session,
    user: models.User,
    today: date_cls,
) -> dict[str, Any] | None:
    templates = load_templates()
    domains = list(user.domains or [])
    if not domains:
        return None

    pool: list[tuple[str, Any]] = []
    for d in domains:
        if d in templates:
            for t in templates[d].tips:
                if t.trigger is None:
                    pool.append((d, t))
    if not pool:
        return None

    cutoff = today.toordinal() - 30
    rows = s.execute(
        select(models.TipLog.tip_id, models.TipLog.shown_on).where(
            models.TipLog.user_id == user.id,
        )
    ).all()
    seen = {tip_id for tip_id, shown_on in rows if shown_on and shown_on.toordinal() >= cutoff}

    fresh = [(d, t) for d, t in pool if t.id not in seen]
    if not fresh:
        fresh = pool  # last-resort fallback

    rnd = random.Random(f"{user.id}-{today.isoformat()}")
    domain, tip = rnd.choice(fresh)
    return {"tip_id": tip.id, "text": tip.text, "domain": domain}


# ---------------------------------------------------------------------------
# GET /plans/today
# ---------------------------------------------------------------------------


class TodayOut(BaseModel):
    plan_id: str | None
    horizon: str = "day"
    date: str
    blocks: list[dict[str, Any]]
    decisions: list[dict[str, Any]]
    tip_of_the_day: dict[str, Any] | None = None
    weekly_pressure: dict[str, dict[str, Any]] = {}
    dynamic_state: dict[str, Any] | None = None
    paused: bool = False
    supersedes: str | None = None


@router.get("/today", response_model=TodayOut)
def get_today(
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> TodayOut:
    user = s.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    today = date_cls.today()
    plan = s.execute(
        select(models.Plan).where(
            models.Plan.user_id == user_id,
            models.Plan.plan_date == today,
            models.Plan.status == "accepted",
        )
    ).scalar_one_or_none()

    dyn = s.execute(
        select(models.DailyDynamicState).where(
            models.DailyDynamicState.user_id == user_id,
            models.DailyDynamicState.state_date == today,
        )
    ).scalar_one_or_none()

    paused = bool(user.paused_until and user.paused_until >= today)
    tip = _pick_tip_of_the_day(s, user, today)

    # Weekly streak pressure (scoring_system.md §7) — surfaced daily, not
    # only on Sunday's review. Read the most recent rollup row per domain.
    iso_year, iso_wk, _ = today.isocalendar()
    iso_week = f"{iso_year}-W{iso_wk:02d}"
    rollup_rows = (
        s.execute(
            select(models.WeeklyPenaltyRollup).where(
                models.WeeklyPenaltyRollup.user_id == user_id,
                models.WeeklyPenaltyRollup.iso_week == iso_week,
            )
        )
        .scalars()
        .all()
    )
    weekly_pressure = {
        r.domain: {
            "streak": int(r.streak_violations),
            "extra_penalty": float(r.extra_penalty),
        }
        for r in rollup_rows
    }

    return TodayOut(
        plan_id=str(plan.id) if plan else None,
        date=today.isoformat(),
        blocks=list(plan.blocks) if plan else [],
        decisions=list(plan.decisions) if plan else [],
        tip_of_the_day=tip,
        weekly_pressure=weekly_pressure,
        dynamic_state=(
            {
                "state_date": dyn.state_date.isoformat(),
                "multipliers": dict(dyn.multipliers or {}),
                "posture": dict(dyn.posture or {}),
                "rationale": dict(dyn.rationale or {}),
            }
            if dyn
            else None
        ),
        paused=paused,
        supersedes=str(plan.supersedes) if plan and plan.supersedes else None,
    )


# ---------------------------------------------------------------------------
# GET /plans?since&until&status — Debates feed index
#
# Surfaces a windowed list of the user's plans so the Debates tab can build
# a history. Spec: api_contract.md §5.
# ---------------------------------------------------------------------------


class PlanSummary(BaseModel):
    plan_id: str
    plan_date: str
    status: str
    iterations: int
    turn_count: int
    created_at: str | None
    accepted_at: str | None


class PlanListOut(BaseModel):
    items: list[PlanSummary]


_LIST_DEFAULT_DAYS = 14
_LIST_MAX_DAYS = 90


@router.get("", response_model=PlanListOut)
def list_plans(
    since: date_cls | None = Query(default=None),
    until: date_cls | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> PlanListOut:
    today = date_cls.today()
    until_d = until or today
    since_d = since or (until_d - timedelta(days=_LIST_DEFAULT_DAYS))
    if since_d > until_d:
        raise HTTPException(status_code=422, detail="`since` must be <= `until`")
    if (until_d - since_d).days > _LIST_MAX_DAYS:
        raise HTTPException(
            status_code=422,
            detail=f"window > {_LIST_MAX_DAYS} days; narrow `since`/`until`",
        )

    # Default: plans the user might want to inspect (committed + escalated).
    # Preview/discarded/superseded are noisy in a debates index.
    statuses = [status_filter] if status_filter else ["accepted", "escalated", "superseded"]

    turn_count = (
        select(
            models.NegotiationTurn.plan_id.label("plan_id"),
            func.count(models.NegotiationTurn.id).label("n"),
        )
        .group_by(models.NegotiationTurn.plan_id)
        .subquery()
    )

    rows = s.execute(
        select(models.Plan, func.coalesce(turn_count.c.n, 0))
        .outerjoin(turn_count, turn_count.c.plan_id == models.Plan.id)
        .where(
            models.Plan.user_id == user_id,
            models.Plan.plan_date >= since_d,
            models.Plan.plan_date <= until_d,
            models.Plan.status.in_(statuses),
        )
        .order_by(models.Plan.plan_date.desc(), models.Plan.created_at.desc())
    ).all()

    return PlanListOut(
        items=[
            PlanSummary(
                plan_id=str(p.id),
                plan_date=p.plan_date.isoformat(),
                status=p.status,
                iterations=int(p.iterations or 0),
                turn_count=int(n or 0),
                created_at=p.created_at.isoformat() if p.created_at else None,
                accepted_at=p.accepted_at.isoformat() if p.accepted_at else None,
            )
            for p, n in rows
        ],
    )


# ---------------------------------------------------------------------------
# GET /plans/{plan_id}
# ---------------------------------------------------------------------------


@router.get("/{plan_id}", response_model=dict[str, Any])
def get_plan(
    plan_id: UUID,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    plan = s.get(models.Plan, plan_id)
    if plan is None or plan.user_id != user_id:
        raise HTTPException(status_code=404, detail="Plan not found")
    return {
        "plan_id": str(plan.id),
        "user_id": str(plan.user_id),
        "plan_date": plan.plan_date.isoformat(),
        "status": plan.status,
        "blocks": list(plan.blocks or []),
        "decisions": list(plan.decisions or []),
        "iterations": plan.iterations,
        "plan_version": plan.plan_version,
        "scoring": plan.scoring,
        "supersedes": str(plan.supersedes) if plan.supersedes else None,
    }


# ---------------------------------------------------------------------------
# GET /plans/{plan_id}/negotiation — Debates tab feed
# ---------------------------------------------------------------------------


@router.get("/{plan_id}/negotiation", response_model=dict[str, Any])
def get_negotiation(
    plan_id: UUID,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    plan = s.get(models.Plan, plan_id)
    if plan is None or plan.user_id != user_id:
        raise HTTPException(status_code=404, detail="Plan not found")
    rows = (
        s.execute(
            select(models.NegotiationTurn)
            .where(
                models.NegotiationTurn.plan_id == plan_id,
            )
            .order_by(models.NegotiationTurn.iteration, models.NegotiationTurn.created_at)
        )
        .scalars()
        .all()
    )
    return {
        "plan_id": str(plan_id),
        "turns": [
            {
                "turn": t.iteration,
                "agent": t.agent,
                "output": t.output,
                "latency_ms": t.latency_ms,
                "tokens_in": t.tokens_in,
                "tokens_out": t.tokens_out,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in rows
        ],
    }


# ---------------------------------------------------------------------------
# POST /plans/generate — manual replan trigger
# ---------------------------------------------------------------------------


class GenerateIn(BaseModel):
    horizon: Literal["day"] = "day"  # MVP scope: per docs, week+ horizons later
    date: date_cls | None = None
    strategy_hint: Literal["push", "consistent", "reduce"] | None = None
    dry_run: bool = False


@router.post("/generate", response_model=dict[str, Any], status_code=status.HTTP_200_OK)
@limiter.limit("20/hour")
def generate_plan(
    request: Request,
    payload: GenerateIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    _check_negotiation_throttle(user_id)

    # Local imports — LangGraph + persistence helpers are heavy, only needed here.
    from ..graph.negotiation import run_negotiation
    from ..services.persistence import _load_planner_inputs, _persist_plan_result

    user = s.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    plan_date = payload.date or (date_cls.today() + timedelta(days=1))
    if user.paused_until and user.paused_until >= plan_date:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PAUSED",
                "message": f"User is paused through {user.paused_until.isoformat()}.",
            },
        )

    try:
        inputs = _load_planner_inputs(s, user, plan_date)
    except Exception as exc:  # noqa: BLE001
        log.exception("plans.generate: load inputs failed user=%s: %s", user_id, exc)
        raise HTTPException(
            status_code=503, detail={"code": "PLANNER_UNAVAILABLE", "message": str(exc)}
        ) from exc

    if payload.strategy_hint is not None:
        # Folded as a hint the planner can read alongside difficulty.
        inputs.setdefault("difficulty", {})["_strategy_hint"] = payload.strategy_hint

    # `prior_plan` and `strategy_hint` are not yet wired into run_negotiation's
    # signature — drop them before invoking. Otherwise TypeError.
    inputs.pop("prior_plan", None)
    inputs.pop("strategy_hint", None)

    try:
        result = run_negotiation(**inputs)
    except Exception as exc:  # noqa: BLE001
        log.exception("plans.generate: negotiation failed user=%s: %s", user_id, exc)
        raise HTTPException(
            status_code=503, detail={"code": "PLANNER_UNAVAILABLE", "message": str(exc)}
        ) from exc

    plan = result.get("plan")
    if plan is None:
        raise HTTPException(
            status_code=503,
            detail={"code": "PLANNER_UNAVAILABLE", "message": "Planner returned no plan."},
        )

    if payload.dry_run:
        return {
            "plan_id": None,
            "status": "preview",
            "plan_date": plan_date.isoformat(),
            "blocks": [
                b.model_dump(mode="json") if hasattr(b, "model_dump") else b for b in plan.blocks
            ],
            "decisions": [
                d.model_dump(mode="json") if hasattr(d, "model_dump") else d
                for d in (plan.decisions or [])
            ],
            "iterations": int(result.get("turn", 0)),
            "timeout_flags": result.get("timeout_flags") or [],
        }

    try:
        new_plan_id = _persist_plan_result(s, user_id, plan_date, result)
        s.commit()
    except Exception as exc:  # noqa: BLE001
        s.rollback()
        log.exception("plans.generate: persist failed user=%s: %s", user_id, exc)
        raise HTTPException(
            status_code=503, detail={"code": "PERSIST_FAILED", "message": str(exc)}
        ) from exc

    return {
        "plan_id": str(new_plan_id) if new_plan_id else None,
        "status": "accepted" if result.get("status") == "resolved" else "escalated",
        "plan_date": plan_date.isoformat(),
        "iterations": int(result.get("turn", 0)),
        "timeout_flags": result.get("timeout_flags") or [],
    }


# ---------------------------------------------------------------------------
# POST /plans/{plan_id}/modify — user-initiated re-negotiation on a block
# ---------------------------------------------------------------------------


class ModifyIn(BaseModel):
    block_id: str
    reason_hint: str | None = None
    user_note: str | None = None


def _serialise_blocks(plan) -> list[dict[str, Any]]:
    return [b.model_dump(mode="json") if hasattr(b, "model_dump") else b for b in plan.blocks]


@router.post("/{plan_id}/modify", response_model=dict[str, Any])
@limiter.limit("20/hour")
def modify_plan(
    request: Request,
    plan_id: UUID,
    payload: ModifyIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    _check_negotiation_throttle(user_id)

    from ..graph.negotiation import run_negotiation
    from ..services.persistence import _load_planner_inputs

    plan = s.get(models.Plan, plan_id)
    if plan is None or plan.user_id != user_id:
        raise HTTPException(status_code=404, detail="Plan not found")
    if plan.status not in ("accepted", "preview"):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PLAN_SUPERSEDED",
                "message": f"Cannot modify plan in status={plan.status}",
            },
        )

    user = s.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    # Build a Negotiator-readable note that points at the contested block.
    note_parts = [f"User requested modify on block_id={payload.block_id}."]
    if payload.reason_hint:
        note_parts.append(f"reason_hint={payload.reason_hint}")
    if payload.user_note:
        note_parts.append(f"note={payload.user_note}")
    note = " ".join(note_parts)

    try:
        inputs = _load_planner_inputs(s, user, plan.plan_date)
    except Exception as exc:  # noqa: BLE001
        log.exception("plans.modify: load inputs failed: %s", exc)
        raise HTTPException(
            status_code=503, detail={"code": "PLANNER_UNAVAILABLE", "message": str(exc)}
        ) from exc
    inputs["user_note"] = note
    inputs.pop("prior_plan", None)
    inputs.pop("strategy_hint", None)

    try:
        result = run_negotiation(**inputs)
    except Exception as exc:  # noqa: BLE001
        log.exception("plans.modify: negotiation failed: %s", exc)
        raise HTTPException(
            status_code=503, detail={"code": "PLANNER_UNAVAILABLE", "message": str(exc)}
        ) from exc

    new_plan = result.get("plan")
    if new_plan is None:
        raise HTTPException(
            status_code=503,
            detail={"code": "PLANNER_UNAVAILABLE", "message": "Planner returned no plan."},
        )

    # Persist as a preview row linked back to the original via supersedes — that
    # gives /accept a stable handle for `alternative_index` (ordering is
    # created_at). Multi-alternative branching lands when Negotiator can return
    # >1 candidate; for MVP one alternative is the contract minimum.
    snapshot = result.get("scoring_snapshot") or {}
    preview = models.Plan(
        user_id=user_id,
        plan_date=plan.plan_date,
        status="preview",
        blocks=[
            b.model_dump(mode="json") if hasattr(b, "model_dump") else b for b in new_plan.blocks
        ],
        decisions=[
            d.model_dump(mode="json") if hasattr(d, "model_dump") else d
            for d in (new_plan.decisions or [])
        ],
        iterations=int(result.get("turn", 0)),
        plan_version=snapshot.get("plan_version") or plan.plan_version,
        scoring=snapshot or None,
        supersedes=plan.id,
    )
    s.add(preview)
    s.flush()
    s.commit()

    outcome = "escalation" if result.get("status") != "resolved" else "alternatives"
    alt = {
        "preview_plan_id": str(preview.id),
        "blocks": list(preview.blocks),
        "decisions": list(preview.decisions),
        "tradeoff": _tradeoff_blurb(plan, preview),
        "rationale": (
            f"Resolved in {preview.iterations} negotiation turn(s)."
            if outcome == "alternatives"
            else "Escalated — negotiator could not converge."
        ),
    }
    return {
        "outcome": outcome,
        "plan_id": str(plan.id),
        "alternatives": [alt],
        "message": (
            "One alternative ready — call /plans/{plan_id}/accept with alternative_index=0."
            if outcome == "alternatives"
            else "Negotiator escalated; pick an option from `alternatives` to commit."
        ),
    }


def _tradeoff_blurb(original, preview) -> str:
    o_blocks = list(original.blocks or [])
    p_blocks = list(preview.blocks or [])
    if len(o_blocks) != len(p_blocks):
        return f"Block count: {len(o_blocks)} → {len(p_blocks)}"
    moved = sum(
        1
        for a, b in zip(o_blocks, p_blocks, strict=True)
        if isinstance(a, dict)
        and isinstance(b, dict)
        and (a.get("start") != b.get("start") or a.get("end") != b.get("end"))
    )
    return f"{moved} block(s) re-timed" if moved else "Plan re-validated; no time changes"


# ---------------------------------------------------------------------------
# POST /plans/{plan_id}/accept — promote a preview alternative to accepted
# ---------------------------------------------------------------------------


class AcceptIn(BaseModel):
    alternative_index: int = Field(ge=0, le=20)


@router.post(
    "/{plan_id}/accept", response_model=dict[str, Any], status_code=status.HTTP_201_CREATED
)
def accept_alternative(
    plan_id: UUID,
    payload: AcceptIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    from datetime import datetime

    plan = s.get(models.Plan, plan_id)
    if plan is None or plan.user_id != user_id:
        raise HTTPException(status_code=404, detail="Plan not found")

    # Self-promotion path: the plan itself is a preview (onboarding seed,
    # chat-proposed alternative, etc). Promote it in place and demote any
    # currently-accepted plan for the same date — including the parent it
    # supersedes — so /today returns this one.
    if plan.status == "preview":
        prior_accepted = (
            s.execute(
                select(models.Plan).where(
                    models.Plan.user_id == user_id,
                    models.Plan.plan_date == plan.plan_date,
                    models.Plan.status == "accepted",
                )
            )
            .scalars()
            .all()
        )
        for p in prior_accepted:
            p.status = "superseded"
        # Demote must hit the DB before the new accept — partial unique index
        # `idx_plans_active` is checked per-statement, not at commit.
        s.flush()
        # Discard sibling previews under the same parent so they don't linger.
        if plan.supersedes is not None:
            siblings = (
                s.execute(
                    select(models.Plan).where(
                        models.Plan.user_id == user_id,
                        models.Plan.supersedes == plan.supersedes,
                        models.Plan.status == "preview",
                        models.Plan.id != plan.id,
                    )
                )
                .scalars()
                .all()
            )
            for sib in siblings:
                sib.status = "discarded"
        plan.status = "accepted"
        plan.accepted_at = datetime.now(UTC)
        s.commit()
        s.refresh(plan)
        return {
            "plan_id": str(plan.id),
            "user_id": str(plan.user_id),
            "plan_date": plan.plan_date.isoformat(),
            "status": plan.status,
            "blocks": list(plan.blocks or []),
            "decisions": list(plan.decisions or []),
            "supersedes": str(plan.supersedes) if plan.supersedes else None,
        }

    previews = (
        s.execute(
            select(models.Plan)
            .where(
                models.Plan.user_id == user_id,
                models.Plan.supersedes == plan_id,
                models.Plan.status == "preview",
            )
            .order_by(models.Plan.created_at)
        )
        .scalars()
        .all()
    )
    if not previews:
        raise HTTPException(status_code=404, detail="No alternatives to accept")
    if payload.alternative_index >= len(previews):
        raise HTTPException(
            status_code=422,
            detail=f"alternative_index out of range (have {len(previews)})",
        )

    chosen = previews[payload.alternative_index]

    # Demote any other accepted plan for the same date.
    prior_accepted = (
        s.execute(
            select(models.Plan).where(
                models.Plan.user_id == user_id,
                models.Plan.plan_date == chosen.plan_date,
                models.Plan.status == "accepted",
            )
        )
        .scalars()
        .all()
    )
    for p in prior_accepted:
        p.status = "superseded"
    s.flush()  # ensure demote lands before the unique index sees the new accept

    chosen.status = "accepted"
    chosen.accepted_at = datetime.now(UTC)

    # Discard sibling preview alternatives — they were never picked.
    for p in previews:
        if p.id != chosen.id:
            p.status = "discarded"

    s.commit()
    s.refresh(chosen)
    return {
        "plan_id": str(chosen.id),
        "user_id": str(chosen.user_id),
        "plan_date": chosen.plan_date.isoformat(),
        "status": chosen.status,
        "blocks": list(chosen.blocks or []),
        "decisions": list(chosen.decisions or []),
        "supersedes": str(chosen.supersedes) if chosen.supersedes else None,
    }


__all__ = ["router"]
