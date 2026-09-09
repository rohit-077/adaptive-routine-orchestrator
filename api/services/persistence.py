"""Persistence callbacks for the scheduler — wires Mode B/C outputs to Postgres
and mirrors patterns into Pinecone.

Spec:
  - data_model.md §1.11 (domain_patterns), §1.15 (daily_dynamic_state),
    §2 (Pinecone namespaces / metadata)
  - agent_prompts.md §3 (Reflection Mode B + Mode C — synthesis cadence,
    rules-base + LLM adjust → final multipliers)
  - scoring_system.md §5.2 (final clamp [0.5, 2.0]), §5.3 (LLM adjust additive)

These are the concrete implementations of the callable signatures in
`api/services/scheduler.py`. Keeping them here means the scheduler module
stays decoupled (LangGraph commit_node uses the same convention).

Final multiplier (per domain) =
    clamp( rules_base[domain] + llm_adjust[domain], 0.5, 2.0 )
where rules_base is a 1.0-anchored deterministic value and llm_adjust is
in [-0.5, +0.5]. On Mode C failure, llm_adjust is {} → multipliers fall back
to rules_base alone, which is "a complete, valid multiplier set" per §3.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from datetime import date as date_cls
from datetime import time as time_cls
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ..db import models
from ..db.session import SessionLocal
from ..schemas import PatternBatch
from ..scoring import DYNAMIC_CLAMP
from ..scoring.dynamic_state import (
    DynamicStateSignal,
    compute_dynamic_state,
)
from . import memory
from .severity_state import build_severity_signal

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Rules catalogue version — sha256 of the rules.yaml file (cached after first
# read). Used by build_scoring_snapshot to seal `plans.scoring.plan_version`.
# Bumping rules.yaml → new digest → audit trail picks up the change without
# any manual version bump.
# ---------------------------------------------------------------------------

_RULES_YAML = Path(__file__).resolve().parents[1] / "scoring" / "rules.yaml"
_rules_version_cache: str | None = None


def _rules_catalogue_version() -> str:
    global _rules_version_cache
    if _rules_version_cache is not None:
        return _rules_version_cache
    try:
        digest = hashlib.sha256(_RULES_YAML.read_bytes()).hexdigest()
    except OSError as exc:
        log.warning("rules_catalogue_version: %s; using 'unknown'", exc)
        digest = "unknown"
    _rules_version_cache = digest
    return digest


# ---------------------------------------------------------------------------
# user_iter — every active user (no soft delete on users; pause is non-skip)
# ---------------------------------------------------------------------------


def user_iter() -> Iterable[UUID]:
    with SessionLocal() as s:
        rows = s.execute(select(models.User.id)).scalars().all()
        return list(rows)


# ---------------------------------------------------------------------------
# Mode B inputs/persist
# ---------------------------------------------------------------------------


def pattern_inputs(user_id: UUID) -> dict[str, Any]:
    """Read 14d completions + checkins + existing patterns for Mode B."""
    from datetime import datetime, timedelta

    cutoff = datetime.now(UTC) - timedelta(days=14)
    with SessionLocal() as s:
        completions = [
            {
                "task_id": str(c.task_id),
                "status": c.status,
                "reason": c.reason,
                "note": c.note,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in s.query(models.Completion)
            .filter(models.Completion.user_id == user_id)
            .filter(models.Completion.created_at >= cutoff)
            .all()
        ]
        checkins = [
            {
                "checkin_date": ck.checkin_date.isoformat(),
                "energy": ck.energy,
                "mood": ck.mood,
                "soreness": ck.soreness,
                "stress": ck.stress,
                "note": ck.note,
            }
            for ck in s.query(models.CheckIn)
            .filter_by(user_id=user_id)
            .filter(models.CheckIn.checkin_date >= cutoff)
            .all()
        ]
        existing = [
            {
                "id": str(p.id),
                "domain": p.domain,
                "body": p.body,
                "weight": float(p.weight),
            }
            for p in s.query(models.DomainPattern).filter_by(user_id=user_id).all()
        ]
    return {
        "completions": completions,
        "checkins": checkins,
        "existing_patterns": existing,
    }


def pattern_persist(user_id: UUID, batch: PatternBatch) -> None:
    """Apply Mode B output to `domain_patterns` + Pinecone `user:<uid>` namespace.

    - new_patterns: insert in Postgres (DB generates id), then mirror to Pinecone.
      We need the generated UUID for the vector id, so we flush before mirroring.
    - updates: bump confidence/weight in Postgres if the pattern still
      qualifies; re-embed only the body changed (not modelled — we just refresh
      metadata).
    - retired: hard-delete from both stores (data_model.md §1.11 has no
      `active` column; the doc treats retire as removal).
    """
    with SessionLocal() as s:
        new_rows: list[models.DomainPattern] = []
        for p in batch.new_patterns:
            domain = p.domains[0] if p.domains else "cross"
            row = models.DomainPattern(
                user_id=user_id,
                domain=domain,
                body=p.text,
                weight=1.0,
            )
            s.add(row)
            new_rows.append(row)

        if new_rows:
            s.flush()  # populate row.id

        for u in batch.updates:
            try:
                pid = UUID(u.id)
            except (ValueError, TypeError):
                log.warning("pattern_persist: skip update with non-UUID id=%s", u.id)
                continue
            row = s.get(models.DomainPattern, pid)
            if row is None:
                continue
            # Confidence isn't a column on domain_patterns — it lives in the
            # vector metadata. We refresh weight defensively (clamps stale rows).
            if u.confidence is not None:
                memory.upsert_pattern(
                    pattern_id=row.id,
                    user_id=user_id,
                    domain=row.domain,
                    body=row.body,
                    weight=float(row.weight),
                    confidence=float(u.confidence),
                )

        for rid in batch.retired:
            try:
                pid = UUID(rid)
            except (ValueError, TypeError):
                log.warning("pattern_persist: skip retire with non-UUID id=%s", rid)
                continue
            row = s.get(models.DomainPattern, pid)
            if row is not None:
                s.delete(row)
            memory.delete_pattern(pattern_id=pid, user_id=user_id)

        s.commit()

        # Mirror new patterns to Pinecone after commit so vector ids match
        # what the user table now exposes.
        for p, row in zip(batch.new_patterns, new_rows, strict=True):
            domain = p.domains[0] if p.domains else "cross"
            memory.upsert_pattern(
                pattern_id=row.id,
                user_id=user_id,
                domain=domain,
                body=p.text,
                weight=float(row.weight),
                confidence=float(p.confidence),
            )

    log.info(
        "pattern_persist user=%s new=%d updates=%d retired=%d",
        user_id,
        len(batch.new_patterns),
        len(batch.updates),
        len(batch.retired),
    )


# ---------------------------------------------------------------------------
# Mode C inputs/persist
# ---------------------------------------------------------------------------


def _build_signal(
    *,
    checkins: list[Any],
    completion_rows: list[tuple[str, str | None]],
    domains: list[str],
) -> tuple[DynamicStateSignal, list[dict[str, Any]]]:
    """Assemble a DynamicStateSignal + per-domain adherence audit rows.

    `completion_rows` is `[(status, goal_domain), ...]` for the last 7 days.
    Domain attribution is via Task→Goal join; tasks without a goal_id are
    counted toward adherence only when their kind has a canonical domain
    mapping (kept conservative — the doc derives domain from goals).
    """
    # adherence_7d[domain] = done / total over the 7d window
    totals: dict[str, int] = {d: 0 for d in domains}
    dones: dict[str, int] = {d: 0 for d in domains}
    for status, dom in completion_rows:
        if dom not in totals:
            continue
        totals[dom] += 1
        if status == "done":
            dones[dom] += 1
    adherence_7d = {d: (dones[d] / totals[d]) for d in domains if totals[d] > 0}

    # streak_days[domain] = consecutive recent days with at least one done
    # (kept simple — finer streak semantics belong in scoring_system.md §7).
    streak_days: dict[str, int] = {}

    # Yesterday's checkin (or most recent within last 7d)
    latest = max(checkins, key=lambda c: c.checkin_date) if checkins else None

    signal = DynamicStateSignal(
        nightly_sleep_hours_last_7=[],  # not yet tracked in DB; rule degrades to no-op
        yesterday_mood=int(latest.mood) if latest is not None else None,
        yesterday_stress=int(latest.stress) if latest and latest.stress is not None else None,
        yesterday_soreness=int(latest.soreness) if latest and latest.soreness is not None else None,
        yesterday_energy=int(latest.energy) if latest is not None else None,
        adherence_7d=adherence_7d,
        streak_days=streak_days,
    )

    audit = [
        {"trigger_id": "adherence_7d", "applied_to": d, "delta": adherence_7d[d]}
        for d in adherence_7d
    ]
    return signal, audit


def state_inputs(user_id: UUID, today: date_cls) -> dict[str, Any]:
    """Read the inputs Mode C needs, with the deterministic rules-base
    resolved per `scoring_system.md §5.2.1`.

    Returns a dict matching `run_state_synthesis` kwargs PLUS a `triggers`
    audit list and a `rules_base_full` dict — the latter is what the
    scheduler tick passes into `state_persist` so the daily_dynamic_state
    row stores both rules-base and llm-adjust separately (data_model.md §1.15).
    """
    from datetime import timedelta

    cutoff = today - timedelta(days=7)
    with SessionLocal() as s:
        user = s.get(models.User, user_id)
        domains = list(user.domains) if user is not None else []

        checkin_rows = list(
            s.query(models.CheckIn)
            .filter_by(user_id=user_id)
            .filter(models.CheckIn.checkin_date >= cutoff)
            .all()
        )
        checkins = [
            {
                "checkin_date": ck.checkin_date.isoformat(),
                "energy": ck.energy,
                "mood": ck.mood,
                "soreness": ck.soreness,
                "stress": ck.stress,
                "note": ck.note,
            }
            for ck in checkin_rows
        ]

        # Completion rows joined to Goal for domain attribution. Tasks
        # without a goal contribute neither to totals nor to adherence —
        # conservative but doc-aligned (adherence is per-goal/domain).
        completion_join = (
            s.query(models.Completion.status, models.Goal.domain)
            .join(models.Task, models.Completion.task_id == models.Task.id)
            .outerjoin(models.Goal, models.Task.goal_id == models.Goal.id)
            .filter(models.Completion.user_id == user_id)
            .filter(models.Completion.created_at >= cutoff)
            .all()
        )
        completions_audit = [{"status": status, "domain": dom} for status, dom in completion_join]

    signal, _audit = _build_signal(
        checkins=checkin_rows,
        completion_rows=[(s_, d_) for s_, d_ in completion_join],
        domains=domains,
    )
    # Resolver returns FINAL multipliers; we only want the deterministic
    # rules_base layer here (no LLM, no clamp) so Mode C sees what the
    # floor says before adding nuance.
    det_result = compute_dynamic_state(signal, llm_adjust=None)
    rules_base = {d: 1.0 + det_result.deterministic_deltas.get(d, 0.0) for d in domains}
    triggers = [
        {
            "trigger_id": rid.split(":", 1)[0],
            "applied_to": rid.split(":", 1)[1] if ":" in rid else None,
            "delta": None,
        }
        for rid in det_result.rules_fired
    ]

    return {
        "domains": domains,
        "checkins": checkins,
        "completions": completions_audit,
        "rules_base": rules_base,
        "reflections": [],
        "recent_patterns": [],
        # Carried through to state_persist via the scheduler payload.
        "triggers": triggers,
    }


def _final_multipliers(
    rules_base: dict[str, float],
    llm_adjust: dict[str, float],
) -> dict[str, float]:
    """rules_base + llm_adjust, clamped to scoring_system.md §5.2 [0.5, 2.0]."""
    lo, hi = DYNAMIC_CLAMP
    out: dict[str, float] = {}
    for d, base in rules_base.items():
        v = float(base) + float(llm_adjust.get(d, 0.0))
        out[d] = max(lo, min(hi, v))
    return out


def state_persist(user_id: UUID, payload: dict[str, Any]) -> None:
    """Insert/replace today's `daily_dynamic_state` row.

    Uses ON CONFLICT (user_id, state_date) to make the job idempotent — a
    re-run on the same date overwrites instead of failing the unique index
    (data_model.md §1.15).
    """
    rules_base = dict(payload.get("rules_base") or {})
    llm_adjust = dict(payload.get("llm_adjust") or {})
    multipliers = _final_multipliers(rules_base, llm_adjust)

    values = dict(
        user_id=user_id,
        state_date=payload["state_date"],
        multipliers=multipliers,
        rules_base=rules_base,
        llm_adjust=llm_adjust,
        posture=dict(payload.get("posture") or {}),
        rationale=dict(payload.get("rationale") or {}),
        signals=dict(payload.get("signals") or {}),
        triggers=list(payload.get("triggers") or []),
        reflection_failed=bool(payload.get("reflection_failed", False)),
    )

    stmt = pg_insert(models.DailyDynamicState).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "state_date"],
        set_={
            k: stmt.excluded[k]
            for k in (
                "multipliers",
                "rules_base",
                "llm_adjust",
                "posture",
                "rationale",
                "signals",
                "triggers",
                "reflection_failed",
            )
        },
    )
    with SessionLocal() as s:
        s.execute(stmt)
        s.commit()
    log.info(
        "state_persist user=%s date=%s failed=%s domains=%d",
        user_id,
        payload["state_date"],
        values["reflection_failed"],
        len(multipliers),
    )


# ---------------------------------------------------------------------------
# Nightly replan — load planner inputs from Postgres, invoke LangGraph,
# persist plan + scoring snapshot + negotiation history.
# ---------------------------------------------------------------------------


def _load_planner_inputs(s, user: models.User, plan_date: date_cls) -> dict[str, Any]:
    """Read every row the Planner / Validator / Negotiator need for one cycle.

    Returns the kwargs accepted by `run_negotiation`. Anything missing falls
    back to the Planner's defaults (empty calendar, empty patterns) — no
    fail-fast here because nightly cron must complete for every user.
    """
    uid = user.id

    # Active goals
    goal_rows = (
        s.execute(
            select(models.Goal).where(
                models.Goal.user_id == uid,
                models.Goal.active.is_(True),
                models.Goal.deleted_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    goals = [
        {
            "id": str(g.id),
            "domain": g.domain,
            "title": g.title,
            "horizon": g.horizon,
            "priority": g.priority,
            "success_metric": g.success_metric,
        }
        for g in goal_rows
    ]

    # Active constraints
    cons_rows = (
        s.execute(
            select(models.Constraint).where(
                models.Constraint.user_id == uid,
                models.Constraint.deleted_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    constraints = [
        {
            "id": str(c.id),
            "kind": c.kind,
            "spec": dict(c.spec or {}),
            "hard": bool(c.hard),
            "source": c.source,
        }
        for c in cons_rows
    ]

    # Calendar events for plan_date (UTC bounds — agents render in user tz)
    day_start = datetime.combine(plan_date, time_cls.min, tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    cal_rows = (
        s.execute(
            select(models.CalendarEvent).where(
                models.CalendarEvent.user_id == uid,
                models.CalendarEvent.starts_at < day_end,
                models.CalendarEvent.ends_at > day_start,
            )
        )
        .scalars()
        .all()
    )
    calendar_events = [
        {
            "id": str(c.id),
            "title": c.title,
            "starts_at": c.starts_at.isoformat(),
            "ends_at": c.ends_at.isoformat(),
            "source": c.source,
        }
        for c in cal_rows
    ]

    # Recent patterns — top 20 by created_at desc, both seed (zeros UUID) and user
    pat_rows = (
        s.execute(
            select(models.DomainPattern)
            .where(models.DomainPattern.user_id.in_([uid, memory.SEED_USER_ID]))
            .order_by(desc(models.DomainPattern.created_at))
            .limit(20)
        )
        .scalars()
        .all()
    )
    patterns = [
        {
            "id": str(p.id),
            "domain": p.domain,
            "body": p.body,
            "weight": float(p.weight),
            "is_seed": p.user_id == memory.SEED_USER_ID,
        }
        for p in pat_rows
    ]

    # Today's dynamic state (the row Mode C wrote at 04:00) → multipliers + id
    dyn_row = s.execute(
        select(models.DailyDynamicState).where(
            models.DailyDynamicState.user_id == uid,
            models.DailyDynamicState.state_date == plan_date,
        )
    ).scalar_one_or_none()
    if dyn_row is None:
        dyn_row = s.execute(
            select(models.DailyDynamicState)
            .where(
                models.DailyDynamicState.user_id == uid,
            )
            .order_by(desc(models.DailyDynamicState.state_date))
            .limit(1)
        ).scalar_one_or_none()
    dynamic_state: dict[str, float] = (
        {k: float(v) for k, v in (dyn_row.multipliers or {}).items()} if dyn_row else {}
    )
    dynamic_state_id = dyn_row.id if dyn_row else None

    # Frozen difficulty + overrides snapshots (read-once at plan generation)
    difficulty_snapshot: dict[str, str] = {
        d: str(level) for d, level in (user.difficulty or {}).items()
    }
    ovr_rows = (
        s.execute(
            select(models.UserRuleOverride.rule_id).where(
                models.UserRuleOverride.user_id == uid,
                models.UserRuleOverride.disabled.is_(True),
            )
        )
        .scalars()
        .all()
    )
    overrides_snapshot = list(ovr_rows)

    # Prior plan (yesterday's accepted) — used by the §6.4 plan-node fallback
    prior_row = s.execute(
        select(models.Plan)
        .where(
            models.Plan.user_id == uid,
            models.Plan.status == "accepted",
            models.Plan.plan_date < plan_date,
        )
        .order_by(desc(models.Plan.plan_date))
        .limit(1)
    ).scalar_one_or_none()
    prior_plan = None
    if prior_row is not None:
        prior_plan = {
            "id": str(prior_row.id),
            "user_id": str(prior_row.user_id),
            "plan_date": prior_row.plan_date.isoformat(),
            "blocks": list(prior_row.blocks or []),
            "decisions": list(prior_row.decisions or []),
            "status": prior_row.status,
        }

    # Surface work_hours from constraints so the Planner can avoid scheduling
    # personal blocks during work. Stored as kind="work_hours" by onboarding.
    work_hours = None
    for c in cons_rows:
        if c.kind == "work_hours":
            spec = dict(c.spec or {})
            work_hours = {
                "start": spec.get("start"),
                "end": spec.get("end"),
                "days": spec.get("days", [0, 1, 2, 3, 4]),
            }
            break

    # The severity/satisfaction functions in scoring/severity.py need real
    # data, not the None every caller used to implicitly pass — see
    # services/severity_state.py for why this was silently dead before.
    severity_state = build_severity_signal(
        s,
        user,
        plan_date,
        cons_rows=cons_rows,
        cal_rows=cal_rows,
    )

    return {
        "user_profile": {
            "id": str(uid),
            "tz": user.tz,
            "wake_time": user.wake_time.isoformat() if user.wake_time else None,
            "domains": list(user.domains or []),
            "notification_frequency": user.notification_frequency,
            "work_hours": work_hours,
        },
        "goals": goals,
        "constraints": constraints,
        "plan_date": plan_date,
        "calendar_events": calendar_events,
        "patterns": patterns,
        "difficulty": difficulty_snapshot,
        "dynamic_state": dynamic_state,
        "severity_state": severity_state,
        # Frozen-snapshot inputs for plans.scoring (§10):
        "difficulty_snapshot": difficulty_snapshot,
        "overrides_snapshot": overrides_snapshot,
        "dynamic_state_id": dynamic_state_id,
        "rules_catalogue_version": _rules_catalogue_version(),
        # Optional Planner hint:
        "prior_plan": prior_plan,
    }


def _persist_plan_result(
    s, user_id: UUID, plan_date: date_cls, result: dict[str, Any]
) -> UUID | None:
    """Insert the new Plan row + every NegotiationTurn from history.

    Returns the new plan id, or None if the cycle escalated without a
    committable plan. The unique index on (user_id, plan_date, status='accepted')
    is honored by demoting any prior accepted plan to 'superseded' first.
    """
    plan = result.get("plan")
    if plan is None:
        return None
    status = "accepted" if result.get("status") == "resolved" else "escalated"

    if status == "accepted":
        prior = s.execute(
            select(models.Plan).where(
                models.Plan.user_id == user_id,
                models.Plan.plan_date == plan_date,
                models.Plan.status == "accepted",
            )
        ).scalar_one_or_none()
        if prior is not None:
            prior.status = "superseded"

    snapshot = result.get("scoring_snapshot") or {}
    plan_version = snapshot.get("plan_version") or _rules_catalogue_version()

    new_plan = models.Plan(
        user_id=user_id,
        plan_date=plan_date,
        status=status,
        blocks=[b.model_dump(mode="json") if hasattr(b, "model_dump") else b for b in plan.blocks],
        decisions=[
            d.model_dump(mode="json") if hasattr(d, "model_dump") else d
            for d in (plan.decisions or [])
        ],
        iterations=int(result.get("turn", 0)),
        plan_version=plan_version,
        scoring=snapshot or None,
        accepted_at=datetime.now(UTC) if status == "accepted" else None,
    )
    s.add(new_plan)
    s.flush()  # populate new_plan.id

    # Negotiation history → audit rows. `turn` may be a pydantic
    # NegotiationTurn (no .get) or a plain dict; handle both.
    def _field(t, name, default=None):
        if hasattr(t, name):
            return getattr(t, name)
        if isinstance(t, dict):
            return t.get(name, default)
        return default

    for i, turn in enumerate(result.get("history") or []):
        out = _field(turn, "output") or {}
        agent = _field(turn, "agent", "unknown")
        iteration = _field(turn, "iteration", i)
        s.add(
            models.NegotiationTurn(
                plan_id=new_plan.id,
                iteration=iteration if iteration is not None else i,
                agent=agent,
                model="",  # populated by per-agent telemetry once wired
                input_state={},
                output=out if isinstance(out, dict) else {"raw": str(out)},
            )
        )

    return new_plan.id


def replan_fn(user_id: UUID) -> None:
    """Nightly replan for one user. Tomorrow's plan is what we generate.

    Order:
      1. Load planner inputs from Postgres (goals, constraints, calendar,
         dynamic state, difficulty/overrides snapshots, prior plan).
      2. Invoke `run_negotiation` (LangGraph) — this is the full plan →
         validate → negotiate cycle, with §6.4 timeout fallbacks.
      3. Persist the resulting Plan + scoring snapshot + NegotiationTurn rows
         in one transaction.

    Failures are logged and swallowed — the scheduler tick must continue
    for the rest of the user list (per scheduler.py docstring).
    """
    # Local import: LangGraph is heavy and only needed at tick time.
    from ..graph.negotiation import run_negotiation

    plan_date = date_cls.today() + timedelta(days=1)
    with SessionLocal() as s:
        user = s.get(models.User, user_id)
        if user is None:
            log.warning("replan_fn: user=%s not found", user_id)
            return
        if user.paused_until and user.paused_until >= plan_date:
            log.info("replan_fn: user=%s paused through %s — skipping", user_id, user.paused_until)
            return
        try:
            inputs = _load_planner_inputs(s, user, plan_date)
        except Exception as exc:  # noqa: BLE001
            log.exception("replan_fn: load inputs failed user=%s: %s", user_id, exc)
            return

        # prior_plan / strategy_hint not yet wired into run_negotiation's signature.
        inputs.pop("prior_plan", None)
        inputs.pop("strategy_hint", None)

        try:
            result = run_negotiation(**inputs)
        except Exception as exc:  # noqa: BLE001
            log.exception("replan_fn: negotiation failed user=%s: %s", user_id, exc)
            return

        try:
            new_plan_id = _persist_plan_result(s, user_id, plan_date, result)
            s.commit()
        except Exception as exc:  # noqa: BLE001
            s.rollback()
            log.exception("replan_fn: persist failed user=%s: %s", user_id, exc)
            return

    log.info(
        "replan_fn: user=%s date=%s status=%s plan_id=%s turns=%d flags=%s",
        user_id,
        plan_date,
        result.get("status"),
        new_plan_id,
        int(result.get("turn", 0)),
        result.get("timeout_flags") or [],
    )


__all__ = [
    "user_iter",
    "pattern_inputs",
    "pattern_persist",
    "state_inputs",
    "state_persist",
    "replan_fn",
]
