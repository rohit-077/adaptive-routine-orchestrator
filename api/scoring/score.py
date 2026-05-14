"""ARO scoring — apply the formula to a Plan.

Formula (scoring_system.md §1):
  hard penalty  = base × min(severity, HARD_SEVERITY_CAP) × category × difficulty × dynamic
  soft penalty  = base × severity × category × difficulty × dynamic   (severity ∈ [0,1])
  preference    = weight × satisfaction × category × difficulty       (reward; no dynamic)

Difficulty multiplier is forced to 1.0 for rule_ids in CONFIG.non_scaling_rules.
Dynamic-state multiplier is per-domain; caller passes a dict (default 1.0).
Per scoring_system.md §1, dynamic_state does NOT apply to rewards — only penalties
get the daily mood-bump. Rewards stay anchored so streaks can't snowball.

The scorer does not compute dynamic-state itself — that's a separate job
(rules_base + Mode C LLM adjust → clamp). Pass it in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import (
    CATEGORY_MULTIPLIER,
    CONFIG,
    DIFFICULTY_MULTIPLIER,
    HARD_SEVERITY_CAP,
    rule_index,
)
from . import severity as _sev


@dataclass
class RuleContribution:
    rule_id: str
    tier: str           # hard | soft | preferences
    domain: str
    raw_signal: float   # severity (hard/soft) or satisfaction (pref)
    contribution: float  # signed: penalties negative, rewards positive


@dataclass
class ScoreResult:
    total: float                            # sum of all contributions (signed)
    penalty_total: float                    # sum of negative contributions
    reward_total: float                     # sum of positive contributions
    by_domain: dict[str, float] = field(default_factory=dict)
    contributions: list[RuleContribution] = field(default_factory=list)


_NON_SCALING: set[str] = set(CONFIG["non_scaling_rules"])


def _difficulty_mult(domain: str, rule_id: str, difficulty: dict[str, str]) -> float:
    if rule_id in _NON_SCALING:
        return 1.0
    level = difficulty.get(domain, "medium")
    return DIFFICULTY_MULTIPLIER.get(level, 1.0)


def _eval_rule(plan: Any, entry: dict[str, Any], state: Any) -> float:
    """Run rule's fn over plan + (each block, then None), return max signal."""
    tier = entry["tier"]
    fn_name = entry.get("severity_function") or entry.get("satisfaction_function")
    fn = (
        _sev.get_severity(fn_name) if tier in ("hard", "soft")
        else _sev.get_satisfaction(fn_name)
    )

    signals = [fn(plan, None, state)]
    for b in getattr(plan, "blocks", []) or []:
        signals.append(fn(plan, b, state))

    if tier == "preferences":
        # satisfaction in [0,1]; take MAX (best opportunity satisfied wins)
        return max(0.0, min(1.0, max(signals)))
    # severity: take MAX (worst violation wins)
    return max(0.0, max(signals))


def score_plan(
    plan: Any,
    state: Any,
    difficulty: dict[str, str] | None = None,
    dynamic_state: dict[str, float] | None = None,
) -> ScoreResult:
    """Score `plan` against all 51 rules.

    Args:
      plan: object exposing `.blocks` (each block has .start, .end, .kind, ...).
      state: SeveritySignal-like; passed through to rule fns.
      difficulty: per-domain level "easy"|"medium"|"hard". Defaults to "medium".
      dynamic_state: per-domain multiplier in [0.5, 2.0]. Defaults to 1.0.
    """
    difficulty = difficulty or {}
    dynamic_state = dynamic_state or {}

    contributions: list[RuleContribution] = []
    by_domain: dict[str, float] = {}
    penalty_total = 0.0
    reward_total = 0.0

    for rid, entry in rule_index().items():
        tier = entry["tier"]
        domain = entry["domain"]
        signal = _eval_rule(plan, entry, state)

        cat = CATEGORY_MULTIPLIER.get(domain, 1.0)
        diff = _difficulty_mult(domain, rid, difficulty)
        dyn = dynamic_state.get(domain, 1.0)

        if tier == "hard":
            sev = min(signal, HARD_SEVERITY_CAP)
            contrib = -float(entry["base_penalty"]) * sev * cat * diff * dyn
        elif tier == "soft":
            sev = min(signal, 1.0)
            contrib = -float(entry["base_penalty"]) * sev * cat * diff * dyn
        else:  # preferences — reward; weight × sat × cat × diff (no dynamic per §1)
            contrib = float(entry["weight"]) * signal * cat * diff

        contributions.append(
            RuleContribution(rid, tier, domain, signal, contrib)
        )
        by_domain[domain] = by_domain.get(domain, 0.0) + contrib
        if contrib < 0:
            penalty_total += contrib
        else:
            reward_total += contrib

    return ScoreResult(
        total=penalty_total + reward_total,
        penalty_total=penalty_total,
        reward_total=reward_total,
        by_domain=by_domain,
        contributions=contributions,
    )


__all__ = ["score_plan", "ScoreResult", "RuleContribution"]
