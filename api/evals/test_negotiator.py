"""Negotiator Agent evals.

Spec: agent_prompts.md §4 + §8 (target: 20 fixtures, top alternative has
0 hard violations).

When Groq isn't configured, `negotiate()` returns a deterministic escalate
stub — that path is verified below without needing a key.
"""

from __future__ import annotations

import pytest

from api.evals.conftest import requires_groq
from api.schemas import ScoredViolation


def _viol(
    rule_id: str, source: str = "rule_hard", severity: float = 0.5, block_index: int = 0
) -> ScoredViolation:
    return ScoredViolation(
        source=source,
        rule_id=rule_id,
        block_index=block_index,
        severity=severity,
        base_penalty=10.0,
        category_multiplier=1.5,
        difficulty_multiplier=1.0,
        dynamic_state_multiplier=1.0,
        penalty=15.0 * severity,
        detail=f"violation of {rule_id}",
    )


# ---------------------------------------------------------------------------
# Deterministic — Groq-not-configured fallback
# ---------------------------------------------------------------------------


def test_negotiator_falls_back_to_escalate_without_key(make_block, make_plan, monkeypatch):
    """If `_llm_client()` returns None, negotiate must escalate cleanly."""
    from api.agents import negotiator as neg

    monkeypatch.setattr(neg, "_llm_client", lambda: None)
    plan = make_plan([make_block(7, 8, "exercise", intensity="high")])
    out = neg.negotiate(plan, [_viol("fit_recovery_after_intense")], turn_number=1)
    assert out.iteration == 1
    assert out.agent == "negotiator"
    assert out.output["status"] == "escalate"
    assert out.output["alternatives"] == []


def test_negotiator_rejects_invalid_turn_number(make_block, make_plan):
    from api.agents.negotiator import negotiate

    plan = make_plan([make_block(7, 8, "exercise", intensity="high")])
    with pytest.raises(ValueError):
        negotiate(plan, [], turn_number=0)
    with pytest.raises(ValueError):
        negotiate(plan, [], turn_number=99)


# ---------------------------------------------------------------------------
# LLM-coupled — schema invariants on the alternatives
# ---------------------------------------------------------------------------


@requires_groq
def test_negotiator_returns_alternatives_with_groq(make_block, make_plan):
    from api.agents.negotiator import negotiate

    plan = make_plan(
        [
            make_block(22, 23, "exercise", intensity="medium", title="Late HIIT"),
        ]
    )
    viol = _viol("fit_no_late_workout", source="rule_soft", severity=0.7)
    out = negotiate(plan, [viol], turn_number=1)
    assert out.iteration == 1
    assert out.agent == "negotiator"
    assert "alternatives" in out.output
    assert out.output["status"] in ("propose", "resolved", "escalate")
