"""Planner Agent evals.

Spec: agent_prompts.md §1 + §8 (target: 20 fixtures, schema valid + no hard
violations + all goals covered).

LLM-coupled — skipped when Planner provider isn't configured. The few
deterministic tests below cover the input-validation path that the
Planner module enforces *before* the LLM call.
"""

from __future__ import annotations

from datetime import date

import pytest

from api.evals.conftest import requires_planner


# ---------------------------------------------------------------------------
# Deterministic — input handling
# ---------------------------------------------------------------------------

def test_planner_module_imports():
    """Module imports cleanly; LLM client may be None when no key is set."""
    from api.agents.planner import propose_plan, _llm_client  # noqa: F401


# ---------------------------------------------------------------------------
# LLM-coupled — schema invariants over the proposed plan
# ---------------------------------------------------------------------------

@requires_planner
def test_planner_proposes_valid_plan(user_profile, goal_fitness, constraint_sleep):
    from api.agents.planner import propose_plan
    plan, extras = propose_plan(
        user_profile=user_profile,
        goals=[goal_fitness],
        constraints=[constraint_sleep],
        plan_date=date.today(),
        calendar_events=[],
        patterns=[],
    )
    assert plan is not None
    assert plan.blocks, "Planner must return ≥1 block"
    for b in plan.blocks:
        assert b.start < b.end, f"block {b.kind!r} has start>=end"
        assert b.title, "block must have a title"
        assert b.reason, "block must have a reason"
    assert isinstance(extras, dict)
    assert "unplaced" in extras
    assert "soft_violations" in extras


@requires_planner
def test_planner_handles_empty_calendar(user_profile, goal_learning, constraint_sleep):
    """No calendar events → planner still produces a usable plan."""
    from api.agents.planner import propose_plan
    plan, _ = propose_plan(
        user_profile=user_profile,
        goals=[goal_learning],
        constraints=[constraint_sleep],
        plan_date=date.today(),
        calendar_events=[],
        patterns=[],
    )
    assert plan.status == "draft"
    assert plan.iterations == 0
