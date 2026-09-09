"""Reflection Agent evals.

Spec: agent_prompts.md §3 + §8 (target: 15 fixtures, pattern confidence ±0.1
of golden).

Two deterministic guards have golden tests:
  - Mode B server-side retire (`run_pattern_synthesis` drops confidence < 0.3
    into `retired`).
  - Mode C rule-5 guard (`_apply_rule5_guard` clamps positive adjustments
    when soreness/stress are elevated).

LLM-coupled paths require Gemini and are skipped without a key.
"""

from __future__ import annotations

from api.evals.conftest import requires_gemini
from api.schemas import DomainStateAdjustment, PatternBatch, PatternUpdate

# ---------------------------------------------------------------------------
# Mode B — server-side retire threshold (deterministic)
# ---------------------------------------------------------------------------


def test_mode_b_retires_low_confidence(monkeypatch):
    """Updates whose new confidence falls below 0.3 land in `retired`."""
    from api.agents import reflection as ref
    from api.services import reflection_jobs

    fake_batch = PatternBatch(
        new_patterns=[],
        updates=[
            PatternUpdate(id="keep", confidence=0.7, evidence_ids=["e1"]),
            PatternUpdate(id="drop", confidence=0.2, evidence_ids=["e2"]),
        ],
        retired=[],
    )
    monkeypatch.setattr(ref, "synthesize_patterns", lambda **kw: fake_batch)

    out = reflection_jobs.run_pattern_synthesis(
        user_id="u1",
        completions=[],
        checkins=[],
        existing_patterns=[],
    )
    update_ids = [u.id for u in out.updates]
    assert "keep" in update_ids
    assert "drop" not in update_ids
    assert "drop" in out.retired


# ---------------------------------------------------------------------------
# Mode C — rule-5 guard (deterministic)
# ---------------------------------------------------------------------------


def test_rule5_guard_clamps_positive_when_high_soreness():
    from api.services.reflection_jobs import _apply_rule5_guard

    adj = DomainStateAdjustment(
        domain="fitness",
        adjustment=0.4,
        posture="pressure",
        rationale="user crushing it",
        signals=[],
    )
    out = _apply_rule5_guard(adj, latest_checkin={"soreness": 4, "stress": 0})
    assert out.adjustment == 0.0
    assert out.posture == "neutral"
    assert any(s.startswith("soreness_") for s in out.signals)


def test_rule5_guard_passes_negative_through():
    from api.services.reflection_jobs import _apply_rule5_guard

    adj = DomainStateAdjustment(
        domain="fitness",
        adjustment=-0.3,
        posture="compassion",
        rationale="user is fried",
        signals=[],
    )
    out = _apply_rule5_guard(adj, latest_checkin={"soreness": 4, "stress": 4})
    assert out.adjustment == -0.3, "negative adjustments untouched"
    assert out.posture == "compassion"


def test_rule5_guard_passes_when_signals_normal():
    from api.services.reflection_jobs import _apply_rule5_guard

    adj = DomainStateAdjustment(
        domain="fitness",
        adjustment=0.4,
        posture="pressure",
        rationale="streak strong",
        signals=[],
    )
    out = _apply_rule5_guard(adj, latest_checkin={"soreness": 1, "stress": 1})
    assert out.adjustment == 0.4
    assert out.posture == "pressure"


# ---------------------------------------------------------------------------
# LLM-coupled
# ---------------------------------------------------------------------------


@requires_gemini
def test_mode_b_returns_pattern_batch_with_gemini():
    from api.agents.reflection import synthesize_patterns

    completions = [
        {
            "task_id": "t1",
            "status": "skipped",
            "kind": "exercise",
            "starts_at": "2026-04-29T20:00:00Z",
            "reason": "low_energy",
        },
        {
            "task_id": "t2",
            "status": "skipped",
            "kind": "exercise",
            "starts_at": "2026-04-30T21:00:00Z",
            "reason": "tired",
        },
        {
            "task_id": "t3",
            "status": "skipped",
            "kind": "exercise",
            "starts_at": "2026-05-01T20:30:00Z",
            "reason": "tired",
        },
    ]
    checkins = [
        {"checkin_date": "2026-04-29", "energy": 2, "mood": 2},
        {"checkin_date": "2026-04-30", "energy": 2, "mood": 3},
    ]
    out = synthesize_patterns(completions=completions, checkins=checkins)
    assert isinstance(out, PatternBatch)
    for p in out.new_patterns:
        assert 0.0 <= p.confidence <= 1.0
        assert p.text
        assert p.evidence_ids
