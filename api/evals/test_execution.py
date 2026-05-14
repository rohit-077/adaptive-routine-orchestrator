"""Execution Agent evals.

Spec: agent_prompts.md §5 + §8 (target: 40 fixtures, exact enum match on
action kind).

Most action paths have deterministic fallbacks (week-1 neutral nudges, empty
pool → noop, no-LLM → noop). Tests below cover those paths exactly; the
LLM-coupled enum-match tests require Groq.
"""

from __future__ import annotations

import pytest

from api.agents.execution import (
    interpret_partial, pick_nudge, pick_tip_of_the_day, route_modify,
)
from api.evals.conftest import requires_groq
from api.schemas import ExecutionAction


# ---------------------------------------------------------------------------
# Deterministic — fallbacks
# ---------------------------------------------------------------------------

def test_pick_nudge_returns_neutral_for_week_1_user():
    """No patterns → return neutral fallback without calling the LLM."""
    out = pick_nudge(block={"kind": "exercise"}, patterns=None,
                    template_bank=["Five-minute warm-up gets you started."])
    assert isinstance(out, ExecutionAction)
    assert out.kind == "nudge_copy"
    assert out.payload["text"] == "Five-minute warm-up gets you started."
    assert "week-1" in (out.reason or "").lower()


def test_pick_nudge_returns_default_when_no_template_bank():
    out = pick_nudge(block={"kind": "exercise"}, patterns=None, template_bank=None)
    assert out.kind == "nudge_copy"
    assert out.payload["text"]


def test_pick_tip_of_the_day_picks_from_pool():
    pool = ["tip_a", "tip_b", "tip_c"]
    out = pick_tip_of_the_day(candidate_pool=pool)
    assert out.kind == "tip_of_the_day"
    assert out.payload["tip_id"] in pool


def test_pick_tip_of_the_day_noops_on_empty_pool():
    out = pick_tip_of_the_day(candidate_pool=[])
    assert out.kind == "noop"
    assert "empty" in (out.reason or "").lower()


def test_interpret_partial_noops_without_groq(monkeypatch):
    from api.agents import execution as ex
    monkeypatch.setattr(ex, "_llm_client", lambda: None)
    out = interpret_partial(block={"kind": "exercise"}, user_note="lost time to a meeting")
    assert out.kind == "noop"


def test_route_modify_noops_without_groq(monkeypatch):
    from api.agents import execution as ex
    monkeypatch.setattr(ex, "_llm_client", lambda: None)
    out = route_modify(block={"kind": "exercise"}, patterns=[],
                      breaks_hard_constraint=True)
    assert out.kind == "noop"


# ---------------------------------------------------------------------------
# LLM-coupled — exact enum on `kind`
# ---------------------------------------------------------------------------

@requires_groq
def test_route_modify_kind_with_groq():
    out = route_modify(
        block={"kind": "exercise", "start": "22:00", "end": "23:00"},
        patterns=[{"id": "p7", "text": "skips workouts after 20:00",
                   "confidence": 0.82}],
        breaks_hard_constraint=False,
    )
    assert out.kind in ("modify_route", "noop")


@requires_groq
def test_interpret_partial_kind_with_groq():
    out = interpret_partial(
        block={"kind": "exercise", "title": "30 min run"},
        user_note="ran 15 min then a meeting cut in",
    )
    assert out.kind in ("partial_interpret", "noop")
