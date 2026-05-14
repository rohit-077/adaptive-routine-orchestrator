"""Constraint Agent evals — fully deterministic.

Spec: agent_prompts.md §2 + §8 (target: 30 fixtures, exact violation match).

These tests run the deterministic severity path (`enrich=False`) so we
exercise the math without the optional Llama 3.1 8B detail-string call.
The LLM path is exercised separately under @requires_groq.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import pytest

from api.agents.constraint import evaluate_plan
from api.scoring.severity import SeveritySignal


def _state() -> SeveritySignal:
    """Default zero-signal state — every field defaulted."""
    return SeveritySignal()


# ---------------------------------------------------------------------------
# 1. Back-to-back high-intensity workouts → fit_recovery_after_intense (hard)
# ---------------------------------------------------------------------------

def test_back_to_back_high_intensity_fires(make_block, make_plan):
    today = make_block(7, 8, "exercise", title="HIIT", intensity="high")
    # Same-day high-intensity — clearly <24h apart
    later = make_block(18, 19, "exercise", title="HIIT2", intensity="high")
    plan = make_plan([today, later])
    out = evaluate_plan(plan, _state(), enrich=False)
    rule_ids = [v.rule_id for v in out]
    assert "fit_recovery_after_intense" in rule_ids


def test_single_high_intensity_does_not_fire(make_block, make_plan):
    plan = make_plan([make_block(7, 8, "exercise", intensity="high")])
    out = evaluate_plan(plan, _state(), enrich=False)
    assert "fit_recovery_after_intense" not in [v.rule_id for v in out]


def test_two_low_intensity_does_not_fire(make_block, make_plan):
    plan = make_plan([
        make_block(7, 8, "exercise", intensity="low"),
        make_block(18, 19, "exercise", intensity="low"),
    ])
    out = evaluate_plan(plan, _state(), enrich=False)
    assert "fit_recovery_after_intense" not in [v.rule_id for v in out]


# ---------------------------------------------------------------------------
# 2. Late workout (within 2h of sleep) → fit_no_late_workout (soft)
# ---------------------------------------------------------------------------

def test_late_workout_fires(make_block, make_plan):
    # The severity fn requires `state.sleep_window_start`. Sleep at 23:00 today
    # → forbid_start = 21:00; a 22:00 workout overlaps the forbidden 2h.
    from datetime import datetime, timezone, date, timedelta
    plan = make_plan([
        make_block(22, 23, "exercise", intensity="medium"),
    ])
    state = _state()
    state.sleep_window_start = datetime.combine(
        date.today(), datetime.min.time(), tzinfo=timezone.utc,
    ).replace(hour=23)
    out = evaluate_plan(plan, state, enrich=False)
    rule_ids = [v.rule_id for v in out]
    assert "fit_no_late_workout" in rule_ids


def test_morning_workout_does_not_fire_late(make_block, make_plan):
    plan = make_plan([
        make_block(7, 8, "exercise", intensity="medium"),
    ])
    out = evaluate_plan(plan, _state(), enrich=False)
    assert "fit_no_late_workout" not in [v.rule_id for v in out]


# ---------------------------------------------------------------------------
# 3. Sleep block too short → sleep_min_duration (hard)
# ---------------------------------------------------------------------------

def test_short_sleep_fires_min_duration(make_block, make_plan):
    """The severity fn reads `plan.sleep_hours` (not block duration) — set it
    explicitly via __dict__ to bypass Pydantic's strict-attribute mode."""
    plan = make_plan([make_block(2, 7, "sleep", title="sleep")])
    plan.__dict__["sleep_hours"] = 5.0
    out = evaluate_plan(plan, _state(), enrich=False)
    rule_ids = [v.rule_id for v in out]
    assert "sleep_min_duration" in rule_ids


def test_seven_hour_sleep_passes(make_block, make_plan):
    plan = make_plan([make_block(23, 6, "sleep", title="sleep")])
    plan.__dict__["sleep_hours"] = 7.0
    out = evaluate_plan(plan, _state(), enrich=False)
    assert "sleep_min_duration" not in [v.rule_id for v in out]


# ---------------------------------------------------------------------------
# 4. Output schema invariants — applies to every fixture
# ---------------------------------------------------------------------------

def test_violation_schema_invariants(make_block, make_plan):
    plan = make_plan([make_block(22, 23, "exercise", intensity="medium")])
    out = evaluate_plan(plan, _state(), enrich=False)
    for v in out:
        assert v.rule_id, "rule_id must be non-empty"
        assert v.severity >= 0.0, "severity is non-negative"
        assert v.penalty >= 0.0, "penalty is non-negative"
        assert v.source in ("rule_hard", "rule_soft"), v.source
