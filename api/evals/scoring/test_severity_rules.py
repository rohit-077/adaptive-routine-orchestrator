"""Regression coverage for api/scoring/severity.py.

Two layers:
  1. A smoke sweep over every registered severity/satisfaction function —
     called with an empty plan + default (all-None) SeveritySignal, which
     must never raise and must return a float in the function's valid
     range. Catches crashes and out-of-range values for any rule, present
     or future, without needing a case per rule.
  2. Targeted cases for the 12 rules implemented in the production-
     readiness pass (were `# TODO` stubs returning 0.0 unconditionally —
     see git history / severity.py's module docstring) plus a few
     representative pre-existing rules, to lock in real behaviour.

Reuses `make_block`/`make_plan` from api/evals/conftest.py.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time

import pytest

from api.scoring.severity import (
    SeveritySignal,
    get_satisfaction,
    get_severity,
    satisfaction_names,
    severity_names,
)


def _dt(h: int, m: int = 0) -> datetime:
    # Must match api/evals/conftest.py's make_block, which anchors block
    # times to date.today() — a fixed date here would silently never
    # overlap a block's real (today-anchored) start/end.
    return datetime.combine(date.today(), time(h, m), tzinfo=UTC)


# ---------------------------------------------------------------------------
# 1. Smoke sweep — every registered rule, minimal inputs, no crash / range OK
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rule_id", sorted(severity_names()))
def test_severity_rule_tolerates_empty_state(rule_id, make_plan):
    fn = get_severity(rule_id)
    result = fn(make_plan([]), None, SeveritySignal())
    assert isinstance(result, float)
    assert result >= 0.0, f"{rule_id} returned a negative severity: {result}"


@pytest.mark.parametrize("rule_id", sorted(satisfaction_names()))
def test_satisfaction_rule_tolerates_empty_state(rule_id, make_plan):
    fn = get_satisfaction(rule_id)
    result = fn(make_plan([]), None, SeveritySignal())
    assert isinstance(result, float)
    assert 0.0 <= result <= 1.0, f"{rule_id} returned {result}, outside [0,1]"


# ---------------------------------------------------------------------------
# 2a. The 12 rules implemented in this pass
# ---------------------------------------------------------------------------


def test_sleep_consistency_within_allowance_is_clean(make_plan):
    fn = get_severity("variance_breach_sleep_start")
    state = SeveritySignal(actual_bedtime=time(23, 10), sleep_window_start=_dt(23, 0))
    assert fn(make_plan([]), None, state) == 0.0


def test_sleep_consistency_breach_scales_with_overage(make_plan):
    fn = get_severity("variance_breach_sleep_start")
    state = SeveritySignal(actual_bedtime=time(1, 0), sleep_window_start=_dt(23, 0))
    # actual 01:00 vs target 23:00 -> 120min apart (wraps midnight), 75min over the 45 allowance
    assert fn(make_plan([]), None, state) == pytest.approx(75 / 45)


def test_post_meal_gap_violation_when_exercise_too_soon(make_block, make_plan):
    meal = make_block(12, 13, "meal")
    soon = make_block(13, 14, "exercise")  # meal ends at 13:00; only ~0min gap
    plan = make_plan([meal, soon])
    result = get_severity("proportional_below_min_post_meal_gap")(plan, None, None)
    assert result > 0.0


def test_post_meal_gap_clean_with_enough_spacing(make_block, make_plan):
    meal = make_block(12, 13, "meal")
    later = make_block(15, 16, "exercise")
    plan = make_plan([meal, later])
    result = get_severity("proportional_below_min_post_meal_gap")(plan, None, None)
    assert result == 0.0


@pytest.mark.parametrize(
    "field_name,rule_id,kind",
    [
        ("screen_within_45min_of_sleep", "binary_screen_within_45min_of_sleep", "severity"),
        ("caffeine_after_14", "binary_caffeine_after_14", "severity"),
        ("phone_present_during_deepwork", "binary_phone_present_during_deepwork", "severity"),
    ],
)
def test_checkin_logged_flags_fire_when_true(field_name, rule_id, kind, make_plan):
    fn = get_severity(rule_id)
    assert fn(make_plan([]), None, SeveritySignal(**{field_name: True})) == 1.0
    assert fn(make_plan([]), None, SeveritySignal(**{field_name: False})) == 0.0
    assert fn(make_plan([]), None, SeveritySignal()) == 0.0  # not logged -> advisory


def test_social_contact_violation_only_when_explicitly_false(make_plan):
    fn = get_severity("binary_no_social_contact_24h")
    assert fn(make_plan([]), None, SeveritySignal(social_contact_24h=True)) == 0.0
    assert fn(make_plan([]), None, SeveritySignal(social_contact_24h=False)) == 1.0
    assert fn(make_plan([]), None, SeveritySignal()) == 0.0  # not logged -> advisory


def test_load_increased_wow_needs_a_baseline(make_plan):
    fn = get_satisfaction("binary_load_increased_wow")
    plan = make_plan([])
    no_baseline = SeveritySignal(weekly_fitness_sessions=3, weekly_fitness_sessions_prior=0)
    increased = SeveritySignal(weekly_fitness_sessions=3, weekly_fitness_sessions_prior=2)
    decreased = SeveritySignal(weekly_fitness_sessions=1, weekly_fitness_sessions_prior=2)
    assert fn(plan, None, no_baseline) == 0.0
    assert fn(plan, None, increased) == 1.0
    assert fn(plan, None, decreased) == 0.0


def test_one_topic_per_block_flags_mixed_tags(make_block, make_plan):
    fn = get_satisfaction("binary_one_topic_per_block")
    clean = make_plan([make_block(9, 10, "deep_work", tags=["math"])])
    mixed = make_plan([make_block(9, 10, "deep_work", tags=["math", "physics"])])
    assert fn(clean, None, None) == 1.0
    assert fn(mixed, None, None) == 0.0


@pytest.mark.parametrize(
    "field_name,rule_id",
    [
        ("meal_times_consistent", "binary_meal_times_within_30min"),
        ("recall_logged", "binary_recall_logged"),
        ("reviewed_within_48h", "binary_reviewed_within_48h"),
        ("sunlight_within_60min", "binary_sunlight_within_60min_of_wake"),
    ],
)
def test_checkin_logged_preferences(field_name, rule_id, make_plan):
    fn = get_satisfaction(rule_id)
    assert fn(make_plan([]), None, SeveritySignal(**{field_name: True})) == 1.0
    assert fn(make_plan([]), None, SeveritySignal()) == 0.0


# ---------------------------------------------------------------------------
# 2b. Representative pre-existing rules, now exercised with real state
#     (Milestone 2 wired `severity_state` end-to-end; these prove the wiring
#     actually reaches functions that were already "done" but silently dead
#     because `state` was always None in production).
# ---------------------------------------------------------------------------


def test_back_to_back_high_intensity_still_fires(make_block, make_plan):
    a = make_block(6, 7, "exercise", intensity="high")
    b = make_block(7 + 5, 7 + 6, "exercise", intensity="high")  # 5h gap, < 24h
    plan = make_plan([a, b])
    assert get_severity("binary_back_to_back_high_intensity")(plan, None, None) == 1.0


def test_fixed_event_overlap_uses_real_state(make_block, make_plan):
    class _Ev:
        def __init__(self, s, e):
            self.starts_at, self.ends_at = s, e

    block = make_block(9, 10, "deep_work")
    plan = make_plan([block])
    clashing = SeveritySignal(fixed_events=[_Ev(_dt(9, 30), _dt(9, 45))])
    clear = SeveritySignal(fixed_events=[_Ev(_dt(14, 0), _dt(15, 0))])
    assert get_severity("binary_overlap_with_fixed_event")(plan, None, clashing) == 1.0
    assert get_severity("binary_overlap_with_fixed_event")(plan, None, clear) == 0.0


def test_meal_spacing_soft_rule(make_block, make_plan):
    # Band is [3, 5] hours between meals.
    tight = make_plan([make_block(12, 13, "meal"), make_block(14, 15, "meal")])  # 1h gap
    fine = make_plan([make_block(12, 13, "meal"), make_block(16, 17, "meal")])  # 3h gap
    fn = get_severity("proportional_outside_band_meal_spacing")
    assert fn(tight, None, None) > 0.0
    assert fn(fine, None, None) == 0.0
