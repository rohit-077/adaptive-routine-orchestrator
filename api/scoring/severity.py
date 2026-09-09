"""ARO scoring — severity & satisfaction function registry.

One callable per rule_id, registered via decorator. The Constraint Agent
emits violations citing rule_id; this module turns each violation into a
non-negative float that the scoring layer multiplies into a penalty.

Source of truth: docs/architecture/scoring_system.md §4 + §6.
Boot validation (api/scoring/__init__.py) asserts every rule_id in
rules.yaml has a callable here.

Conventions:
  - Hard severities may exceed 1.0 (clamped to HARD_SEVERITY_CAP downstream).
  - Soft severities are clamped to [0, 1] inside the function.
  - Preference satisfactions return [0, 1].
  - All functions take (plan, block, state) — block may be None for
    plan-level rules (e.g. weekly_sessions). state carries user metrics,
    check-ins, and rolling rollups.
  - Every rule below now reads real data — `state` is built by
    `services.severity_state.build_severity_signal` and threaded through
    `_load_planner_inputs`, not left as `None`. A few fields
    (diet macros, step count, home-cooked ratio) still have no data source
    anywhere in ARO — no nutrition or fitness-tracker integration exists —
    so those functions stay advisory-zero until that's built; that's a new
    feature, not a bug. Tests live in api/evals/scoring/.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# Registries
# ---------------------------------------------------------------------------

SeverityFn = Callable[[Any, Any | None, Any], float]
SatisfactionFn = Callable[[Any, Any | None, Any], float]

_severity: dict[str, SeverityFn] = {}
_satisfaction: dict[str, SatisfactionFn] = {}


def severity(name: str) -> Callable[[SeverityFn], SeverityFn]:
    def deco(fn: SeverityFn) -> SeverityFn:
        if name in _severity:
            raise RuntimeError(f"duplicate severity registration: {name}")
        _severity[name] = fn
        return fn

    return deco


def satisfaction(name: str) -> Callable[[SatisfactionFn], SatisfactionFn]:
    def deco(fn: SatisfactionFn) -> SatisfactionFn:
        if name in _satisfaction:
            raise RuntimeError(f"duplicate satisfaction registration: {name}")
        _satisfaction[name] = fn
        return fn

    return deco


def get_severity(name: str) -> SeverityFn:
    return _severity[name]


def get_satisfaction(name: str) -> SatisfactionFn:
    return _satisfaction[name]


def severity_names() -> set[str]:
    return set(_severity.keys())


def satisfaction_names() -> set[str]:
    return set(_satisfaction.keys())


# ---------------------------------------------------------------------------
# Common templates (scoring_system.md §4.1) — used by registered fns below
# ---------------------------------------------------------------------------


def proportional_below_min(actual: float, target: float) -> float:
    if target <= 0:
        return 0.0
    return max(0.0, (target - actual) / target)


def proportional_above_max(actual: float, target: float) -> float:
    if target <= 0:
        return 0.0
    return max(0.0, (actual - target) / target)


def proportional_outside_band(actual: float, lo: float, hi: float) -> float:
    if actual < lo:
        return proportional_below_min(actual, lo)
    if actual > hi:
        return proportional_above_max(actual, hi)
    return 0.0


def count_above_max(count: int, cap: int) -> float:
    if cap <= 0:
        return 1.0 if count > 0 else 0.0
    return max(0.0, (count - cap) / cap)


def variance_breach(actual_min: float, target_min: float, allowed_min: float) -> float:
    if allowed_min <= 0:
        return 0.0
    delta = abs(actual_min - target_min)
    return max(0.0, (delta - allowed_min) / allowed_min)


def soft(x: float) -> float:
    return min(1.0, max(0.0, x))


# ---------------------------------------------------------------------------
# Hard rule severity functions
# ---------------------------------------------------------------------------


@severity("binary_back_to_back_high_intensity")
def _fit_recovery(plan, block, state) -> float:
    """Two high-intensity exercise blocks scheduled with <24h between them."""
    sessions = sorted(
        (
            b
            for b in plan.blocks
            if getattr(b, "kind", None) == "exercise" and getattr(b, "intensity", None) == "high"
        ),
        key=lambda x: x.start,
    )
    for a, b in zip(sessions, sessions[1:]):  # noqa: B905 — pairwise; lengths always differ by 1
        gap_hours = (b.start - a.end).total_seconds() / 3600
        if gap_hours < 24:
            return 1.0
    return 0.0


@severity("signal_check_low_energy_or_sore")
def _fit_injury(plan, block, state) -> float:
    ci = getattr(state, "yesterday_checkin", None)
    if ci is None:
        return 0.0
    if (ci.energy is not None and ci.energy <= 2) or (ci.soreness is not None and ci.soreness >= 3):
        return 1.0
    return 0.0


@severity("proportional_below_min_weekly_sessions")
def _fit_min_weekly(plan, block, state) -> float:
    target = 3
    actual = getattr(state, "weekly_fitness_sessions", 0)
    return proportional_below_min(actual, target)


@severity("proportional_below_min_protein")
def _diet_protein(plan, block, state) -> float:
    target = getattr(state, "target_protein_g", None)
    if not target:
        return 0.0  # advisory until user_metrics present
    actual = getattr(state, "actual_protein_g", 0)
    return proportional_below_min(actual, target)


@severity("proportional_below_min_water")
def _diet_water(plan, block, state) -> float:
    target = getattr(state, "target_water_ml", None)
    if not target:
        return 0.0
    actual = getattr(state, "actual_water_ml", 0)
    return proportional_below_min(actual, target)


@severity("proportional_deviation_kcal")
def _diet_kcal(plan, block, state) -> float:
    target = getattr(state, "target_kcal", None)
    if not target:
        return 0.0
    actual = getattr(state, "actual_kcal", target)
    band = 0.10
    deviation = abs(actual - target) / target
    return max(0.0, deviation - band) / band if band > 0 else 0.0


@severity("proportional_below_min_focus_minutes")
def _learn_daily(plan, block, state) -> float:
    target = 60
    actual = sum(
        int((b.end - b.start).total_seconds() // 60)
        for b in plan.blocks
        if getattr(b, "kind", None) == "deep_work"
    )
    return proportional_below_min(actual, target)


@severity("binary_back_to_back_no_break")
def _learn_break(plan, block, state) -> float:
    """Two deep_work blocks adjacent with <10 min gap → violation."""
    deep = sorted(
        (b for b in plan.blocks if getattr(b, "kind", None) == "deep_work"),
        key=lambda x: x.start,
    )
    for a, b in zip(deep, deep[1:]):  # noqa: B905 — pairwise; lengths always differ by 1
        gap_min = (b.start - a.end).total_seconds() / 60
        if gap_min < 10:
            return 1.0
    return 0.0


@severity("binary_block_without_goal_id")
def _learn_goal_alignment(plan, block, state) -> float:
    for b in plan.blocks:
        if getattr(b, "kind", None) in ("deep_work", "shallow") and not getattr(b, "goal_id", None):
            return 1.0
    return 0.0


@severity("proportional_below_min_sleep_hours")
def _sleep_min(plan, block, state) -> float:
    target = 7.0
    actual = getattr(plan, "sleep_hours", target)
    return proportional_below_min(actual, target)  # uncapped (hard rule)


@severity("variance_breach_sleep_start")
def _sleep_consistency(plan, block, state) -> float:
    """Actual bedtime (self-reported, previous night) vs. the target
    sleep-window start — allow ±45min before penalising (sleep.yaml
    sleep_consistency rule)."""
    actual = getattr(state, "actual_bedtime", None)
    target = getattr(state, "sleep_window_start", None)
    if actual is None or target is None:
        return 0.0
    actual_min = actual.hour * 60 + actual.minute
    target_min = target.hour * 60 + target.minute
    delta = abs(actual_min - target_min)
    delta = min(delta, 1440 - delta)  # wrap across midnight
    return variance_breach(delta, 0, 45)


@severity("binary_alternative_reduces_sleep_below_min")
def _sleep_protected(plan, block, state) -> float:
    return 0.0  # evaluated by Negotiator path; default no-op for plan rescore


@severity("binary_no_deepwork_block_60min")
def _career_deepwork(plan, block, state) -> float:
    for b in plan.blocks:
        if getattr(b, "kind", None) == "deep_work":
            mins = (b.end - b.start).total_seconds() / 60
            if mins >= 60:
                return 0.0
    return 1.0


@severity("binary_overlap_with_fixed_event")
def _career_commitments(plan, block, state) -> float:
    fixed = getattr(state, "fixed_events", []) or []
    for b in plan.blocks:
        for ev in fixed:
            if b.start < ev.ends_at and b.end > ev.starts_at:
                return 1.0
    return 0.0


@severity("binary_no_block_tagged_top_task")
def _career_top_task(plan, block, state) -> float:
    for b in plan.blocks:
        if getattr(b, "tags", None) and "top_task" in b.tags:
            return 0.0
    return 1.0


@severity("proportional_below_min_offload_minutes")
def _mental_offload(plan, block, state) -> float:
    target = 20
    actual = sum(
        int((b.end - b.start).total_seconds() // 60)
        for b in plan.blocks
        if getattr(b, "kind", None) in ("mental_offload", "reflection")
    )
    return proportional_below_min(actual, target)


@severity("signal_check_low_mood_or_stress")
def _mental_overload(plan, block, state) -> float:
    ci = getattr(state, "yesterday_checkin", None)
    if ci is None:
        return 0.0
    if (ci.mood is not None and ci.mood <= 2) or (ci.stress is not None and ci.stress >= 3):
        return 1.0
    return 0.0


# ---------------------------------------------------------------------------
# Soft rule severity functions (each returns soft(...) ≤ 1)
# ---------------------------------------------------------------------------


@severity("time_window_breach_late_workout")
def _fit_late(plan, block, state) -> float:
    if block is None or getattr(block, "kind", None) != "exercise":
        return 0.0
    sleep_start = getattr(state, "sleep_window_start", None)
    if sleep_start is None:
        return 0.0
    from datetime import timedelta

    forbid_start = sleep_start - timedelta(hours=2)
    overlap = max(
        0.0,
        (min(block.end, sleep_start) - max(block.start, forbid_start)).total_seconds() / 60,
    )
    return soft(overlap / 120)


@severity("proportional_below_min_post_meal_gap")
def _fit_post_meal(plan, block, state) -> float:
    """Exercising too soon after eating — gap to the nearest prior meal
    should be >= 60 min. Plan-shape only, no state dependency."""
    target = 60.0
    meals = sorted(
        (b for b in plan.blocks if getattr(b, "kind", None) == "meal"),
        key=lambda x: x.start,
    )
    worst = 0.0
    for ex in (b for b in plan.blocks if getattr(b, "kind", None) == "exercise"):
        prior = [m for m in meals if m.end <= ex.start]
        if not prior:
            continue
        nearest = max(prior, key=lambda m: m.end)
        gap = (ex.start - nearest.end).total_seconds() / 60
        worst = max(worst, proportional_below_min(gap, target))
    return soft(worst)


@severity("proportional_above_max_session_duration")
def _fit_dur(plan, block, state) -> float:
    if block is None or getattr(block, "kind", None) != "exercise":
        return 0.0
    mins = (block.end - block.start).total_seconds() / 60
    return soft(proportional_above_max(mins, 90))


@severity("count_above_max_ultraprocessed")
def _diet_up(plan, block, state) -> float:
    n = getattr(state, "weekly_ultraprocessed_meals", 0)
    return soft(count_above_max(n, 2))


@severity("proportional_outside_band_meal_spacing")
def _diet_spacing(plan, block, state) -> float:
    """Meal-to-meal gaps should fall in [3, 5] hours; severity = max breach."""
    meals = sorted(
        (b for b in plan.blocks if getattr(b, "kind", None) == "meal"),
        key=lambda x: x.start,
    )
    worst = 0.0
    for a, b in zip(meals, meals[1:]):  # noqa: B905 — pairwise; lengths always differ by 1
        gap_h = (b.start - a.end).total_seconds() / 3600
        worst = max(worst, proportional_outside_band(gap_h, 3.0, 5.0))
    return soft(worst)


@severity("binary_screen_within_45min_of_sleep")
def _sleep_screens(plan, block, state) -> float:
    """Self-reported in the previous night's check-in — no plan signal
    can tell us this happened."""
    return 1.0 if getattr(state, "screen_within_45min_of_sleep", None) else 0.0


@severity("binary_no_winddown_block")
def _sleep_winddown(plan, block, state) -> float:
    for b in plan.blocks:
        if getattr(b, "kind", None) == "wind_down":
            return 0.0
    return 1.0


@severity("binary_caffeine_after_14")
def _sleep_caffeine(plan, block, state) -> float:
    return 1.0 if getattr(state, "caffeine_after_14", None) else 0.0


@severity("proportional_above_max_deepwork")
def _learn_deepwork_cap(plan, block, state) -> float:
    if block is None or getattr(block, "kind", None) != "deep_work":
        return 0.0
    mins = (block.end - block.start).total_seconds() / 60
    return soft(proportional_above_max(mins, 120))


@severity("proportional_above_max_start_hour")
def _learn_morning(plan, block, state) -> float:
    if block is None or getattr(block, "kind", None) != "deep_work":
        return 0.0
    if block.start.hour < 12:
        return 0.0
    hours_late = (block.start.hour - 12) + block.start.minute / 60
    return soft(hours_late / 8)


@severity("binary_phone_present_during_deepwork")
def _learn_distract(plan, block, state) -> float:
    return 1.0 if getattr(state, "phone_present_during_deepwork", None) else 0.0


@severity("count_above_max_meetings")
def _career_meet(plan, block, state) -> float:
    n = sum(1 for b in plan.blocks if getattr(b, "kind", None) == "meeting")
    return soft(count_above_max(n, 4))


@severity("count_above_max_distinct_kinds")
def _career_switch(plan, block, state) -> float:
    kinds = {getattr(b, "kind", None) for b in plan.blocks}
    kinds.discard(None)
    return soft(count_above_max(len(kinds), 4))


@severity("count_above_max_admin_blocks")
def _career_admin(plan, block, state) -> float:
    n = sum(1 for b in plan.blocks if getattr(b, "kind", None) == "admin")
    return soft(count_above_max(n, 1))


@severity("binary_back_to_back_intensive")
def _mental_breaks(plan, block, state) -> float:
    """Two cognitively intensive blocks (deep_work | meeting) adjacent <10 min."""
    intensive = sorted(
        (b for b in plan.blocks if getattr(b, "kind", None) in ("deep_work", "meeting")),
        key=lambda x: x.start,
    )
    for a, b in zip(intensive, intensive[1:]):  # noqa: B905 — pairwise; lengths always differ by 1
        gap_min = (b.start - a.end).total_seconds() / 60
        if gap_min < 10:
            return 1.0
    return 0.0


@severity("binary_no_social_contact_24h")
def _mental_social(plan, block, state) -> float:
    """Violation only if the user explicitly logged "no contact" — None
    (never asked / not logged) stays advisory, not a violation."""
    flag = getattr(state, "social_contact_24h", None)
    if flag is None:
        return 0.0
    return 0.0 if flag else 1.0


# ---------------------------------------------------------------------------
# Preference satisfaction functions — return [0, 1]
# ---------------------------------------------------------------------------


@satisfaction("binary_workout_morning")
def _pref_fit_morning(plan, block, state) -> float:
    for b in plan.blocks:
        if getattr(b, "kind", None) == "exercise":
            return 1.0 if b.start.hour < 12 else 0.0
    return 0.0


@satisfaction("proportional_in_band_steps")
def _pref_steps(plan, block, state) -> float:
    steps = getattr(state, "actual_steps", 0)
    if steps >= 10000:
        return 1.0
    if steps <= 6000:
        return 0.0
    return (steps - 6000) / 4000


@satisfaction("binary_load_increased_wow")
def _pref_overload(plan, block, state) -> float:
    """This week's exercise-session count vs. last week's. No prior-week
    baseline yet (new user) → not satisfied, not penalised — 0.0."""
    prior = getattr(state, "weekly_fitness_sessions_prior", 0)
    current = getattr(state, "weekly_fitness_sessions", 0)
    if prior <= 0:
        return 0.0
    return 1.0 if current > prior else 0.0


@satisfaction("proportional_home_cooked_ratio")
def _pref_homecooked(plan, block, state) -> float:
    total = getattr(state, "total_meals", 0)
    if not total:
        return 0.0
    return min(1.0, getattr(state, "home_cooked_meals", 0) / total)


@satisfaction("proportional_in_band_fiber")
def _pref_fiber(plan, block, state) -> float:
    g = getattr(state, "actual_fiber_g", 0)
    if g >= 35:
        return 1.0
    if g <= 25:
        return 0.0
    return (g - 25) / 10


@satisfaction("binary_meal_times_within_30min")
def _pref_meal_times(plan, block, state) -> float:
    return 1.0 if getattr(state, "meal_times_consistent", None) else 0.0


@satisfaction("binary_recall_logged")
def _pref_recall(plan, block, state) -> float:
    return 1.0 if getattr(state, "recall_logged", None) else 0.0


@satisfaction("binary_reviewed_within_48h")
def _pref_spaced(plan, block, state) -> float:
    return 1.0 if getattr(state, "reviewed_within_48h", None) else 0.0


@satisfaction("binary_one_topic_per_block")
def _pref_single(plan, block, state) -> float:
    """Plan-shape only: a deep_work/shallow block carrying more than one
    tag is treated as mixing topics."""
    for b in plan.blocks:
        if (
            getattr(b, "kind", None) in ("deep_work", "shallow")
            and len(getattr(b, "tags", None) or []) > 1
        ):
            return 0.0
    return 1.0


@satisfaction("binary_sunlight_within_60min_of_wake")
def _pref_light(plan, block, state) -> float:
    return 1.0 if getattr(state, "sunlight_within_60min", None) else 0.0


@satisfaction("binary_env_optimized")
def _pref_env(plan, block, state) -> float:
    return 1.0 if getattr(state, "env_optimized", False) else 0.0


@satisfaction("binary_nap_under_30min_before_15")
def _pref_nap(plan, block, state) -> float:
    for b in plan.blocks:
        if getattr(b, "kind", None) == "nap":
            mins = (b.end - b.start).total_seconds() / 60
            if mins < 30 and b.start.hour < 15:
                return 1.0
            return 0.0
    return 1.0  # no nap = trivially satisfies


@satisfaction("binary_weekly_skill_block")
def _pref_skill(plan, block, state) -> float:
    return 1.0 if getattr(state, "weekly_skill_block_present", False) else 0.0


@satisfaction("binary_weekly_networking")
def _pref_network(plan, block, state) -> float:
    return 1.0 if getattr(state, "weekly_networking_done", False) else 0.0


@satisfaction("binary_deepwork_before_first_meeting")
def _pref_career_morning(plan, block, state) -> float:
    first_meet = next(
        (
            b
            for b in sorted(plan.blocks, key=lambda x: x.start)
            if getattr(b, "kind", None) == "meeting"
        ),
        None,
    )
    if first_meet is None:
        return 1.0
    for b in plan.blocks:
        if getattr(b, "kind", None) == "deep_work" and b.end <= first_meet.start:
            return 1.0
    return 0.0


@satisfaction("binary_mindfulness_block_today")
def _pref_mindful(plan, block, state) -> float:
    return 1.0 if any(getattr(b, "kind", None) == "mindfulness" for b in plan.blocks) else 0.0


@satisfaction("binary_scroll_under_30")
def _pref_scroll(plan, block, state) -> float:
    return 1.0 if getattr(state, "scroll_minutes_today", 0) < 30 else 0.0


@satisfaction("binary_reflection_logged_today")
def _pref_reflect(plan, block, state) -> float:
    return 1.0 if getattr(state, "reflection_logged_today", False) else 0.0


# ---------------------------------------------------------------------------
# Dataclass for Constraint Agent / Negotiator handoff
# ---------------------------------------------------------------------------


@dataclass
class SeveritySignal:
    """Lightweight container carrying state inputs into severity functions.
    Keeps signature stable as new fields are added without churning every fn.

    Built by `services.severity_state.build_severity_signal`. Fields below
    with no data source anywhere in ARO yet (diet macros, step count,
    home-cooked ratio, scroll time, env_optimized) keep their defaults —
    wiring real nutrition/fitness-tracker/screen-time integrations is a new
    feature, not part of this fix.
    """

    yesterday_checkin: Any | None = None
    sleep_window_start: Any | None = None
    fixed_events: list[Any] | None = None
    target_protein_g: float | None = None
    actual_protein_g: float | None = None
    target_water_ml: float | None = None
    actual_water_ml: float | None = None
    target_kcal: float | None = None
    actual_kcal: float | None = None
    weekly_fitness_sessions: int = 0
    weekly_fitness_sessions_prior: int = 0
    weekly_ultraprocessed_meals: int = 0
    actual_steps: int = 0
    home_cooked_meals: int = 0
    total_meals: int = 0
    actual_fiber_g: float = 0.0
    env_optimized: bool = False
    weekly_skill_block_present: bool = False
    weekly_networking_done: bool = False
    scroll_minutes_today: int = 0
    reflection_logged_today: bool = False
    # Self-reported in the prior night's check-in (see checkins.py `answers`,
    # parsed by severity_state.py) — None means "not logged", not "false".
    caffeine_after_14: bool | None = None
    screen_within_45min_of_sleep: bool | None = None
    phone_present_during_deepwork: bool | None = None
    social_contact_24h: bool | None = None
    recall_logged: bool | None = None
    reviewed_within_48h: bool | None = None
    sunlight_within_60min: bool | None = None
    meal_times_consistent: bool | None = None
    actual_bedtime: Any | None = None
