"""APScheduler jobs — nightly replan + reflection synthesis (+ later: nudges).

Spec: docs/architecture/agent_prompts.md §3 (Modes B and C cadence) and
data_model.md (`daily_dynamic_state`). Cron strings come from settings:

  - settings.nightly_replan_cron        — invokes the negotiation graph
                                          for tomorrow's plan per user.
  - settings.reflection_synthesis_cron  — runs Mode B (patterns) and
                                          Mode C (state) per user.

Per agent_prompts.md §3: Mode C runs at 04:00 user-local **before** plan
generation. The default cron `0 4 * * *` lines up; per-user timezone
sequencing is a downstream concern (handled by computing `state_date` from
the user's tz inside the per-user callback, not in the cron expression).

Persistence lives in caller-provided callbacks (`persist_dynamic_state`,
`persist_pattern_batch`). The scheduler only orchestrates — it does not
own the DB. This matches LangGraph's commit_node pattern.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from datetime import date as date_cls
from typing import Any
from uuid import UUID

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from ..config import settings
from .reflection_jobs import run_pattern_synthesis, run_state_synthesis

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Per-user callback signatures
# ---------------------------------------------------------------------------
# Each one returns either the inputs needed by the agents, or persists a
# result. Keeping them as injectable callables means the scheduler module
# stays decoupled from the (currently stub) DB layer.

UserIter = Callable[[], Iterable[UUID]]

# (user_id) -> dict matching reflection_jobs.run_pattern_synthesis kwargs
PatternInputsFn = Callable[[UUID], dict[str, Any]]

# (user_id, PatternBatch) -> None
PatternPersistFn = Callable[[UUID, Any], None]

# (user_id) -> dict matching reflection_jobs.run_state_synthesis kwargs
StateInputsFn = Callable[[UUID, date_cls], dict[str, Any]]

# (user_id, dict from run_state_synthesis) -> None
StatePersistFn = Callable[[UUID, dict[str, Any]], None]


# ---------------------------------------------------------------------------
# Job bodies — what the cron actually fires
# ---------------------------------------------------------------------------


def reflection_synthesis_tick(
    *,
    user_iter: UserIter,
    pattern_inputs: PatternInputsFn,
    pattern_persist: PatternPersistFn,
    state_inputs: StateInputsFn,
    state_persist: StatePersistFn,
    today: date_cls | None = None,
) -> None:
    """One nightly tick: run Mode B + Mode C for every active user.

    Order matters: Mode B first (patterns may feed Mode C's `recent_patterns`
    via the inputs callback). Failures on one user never abort the tick —
    the doc's failure handling is per-user, not per-batch.
    """
    today = today or date_cls.today()
    users = list(user_iter())
    log.info("reflection tick: %d users, date=%s", len(users), today)

    for uid in users:
        # Mode B
        try:
            pinp = pattern_inputs(uid)
            batch = run_pattern_synthesis(user_id=uid, **pinp)
            pattern_persist(uid, batch)
        except Exception as exc:  # noqa: BLE001 — must not abort tick
            log.exception("Mode B failed for user=%s: %s", uid, exc)

        # Mode C
        try:
            sinp = state_inputs(uid, today)
            payload = run_state_synthesis(user_id=uid, state_date=today, **sinp)
            state_persist(uid, payload)
        except Exception as exc:  # noqa: BLE001
            log.exception("Mode C failed for user=%s: %s", uid, exc)


def nightly_replan_tick(
    *,
    user_iter: UserIter,
    replan_fn: Callable[[UUID], None],
    rollup_fn: Callable[[UUID], Any] | None = None,
) -> None:
    """Per-user: weekly streak rollup → tomorrow's plan via LangGraph.

    Order matters per scoring_system.md §7: the rollup writes
    `weekly_penalty_rollup` so the planner can read fresh `extra_penalty`
    values when it runs. A rollup failure is logged but does NOT abort the
    user's replan — yesterday's rollup is still better than skipping the
    plan. Failures on one user never abort the tick.
    """
    for uid in user_iter():
        if rollup_fn is not None:
            try:
                rollup_fn(uid)
            except Exception as exc:  # noqa: BLE001
                log.exception("rollup failed for user=%s: %s", uid, exc)
        try:
            replan_fn(uid)
        except Exception as exc:  # noqa: BLE001
            log.exception("nightly replan failed for user=%s: %s", uid, exc)


# ---------------------------------------------------------------------------
# Scheduler factory
# ---------------------------------------------------------------------------


def build_scheduler(
    *,
    user_iter: UserIter,
    pattern_inputs: PatternInputsFn,
    pattern_persist: PatternPersistFn,
    state_inputs: StateInputsFn,
    state_persist: StatePersistFn,
    replan_fn: Callable[[UUID], None],
    rollup_fn: Callable[[UUID], Any] | None = None,
    timezone: str = "UTC",
) -> BackgroundScheduler:
    """Build a configured (but not started) BackgroundScheduler.

    Caller invokes `.start()` on FastAPI startup and `.shutdown(wait=False)`
    on shutdown. Both crons come from settings — see .env.
    """
    sched = BackgroundScheduler(timezone=timezone)

    sched.add_job(
        func=reflection_synthesis_tick,
        trigger=CronTrigger.from_crontab(settings.reflection_synthesis_cron, timezone=timezone),
        id="reflection_synthesis",
        name="Reflection Mode B + Mode C",
        kwargs=dict(
            user_iter=user_iter,
            pattern_inputs=pattern_inputs,
            pattern_persist=pattern_persist,
            state_inputs=state_inputs,
            state_persist=state_persist,
        ),
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
    )

    sched.add_job(
        func=nightly_replan_tick,
        trigger=CronTrigger.from_crontab(settings.nightly_replan_cron, timezone=timezone),
        id="nightly_replan",
        name="Nightly replan via LangGraph",
        kwargs=dict(user_iter=user_iter, replan_fn=replan_fn, rollup_fn=rollup_fn),
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
    )

    return sched


__all__ = [
    "build_scheduler",
    "reflection_synthesis_tick",
    "nightly_replan_tick",
]
