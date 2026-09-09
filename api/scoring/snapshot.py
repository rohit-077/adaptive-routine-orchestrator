"""Plan-scoring snapshot writer — produces the JSONB stored in `plans.scoring`.

Spec:
  - data_model.md §1.17 (column shape: net_penalty, max_possible_penalty,
    adherence_pct, hard/soft_violations, rewards, breakdown,
    difficulty_snapshot, overrides_snapshot, dynamic_state_id,
    scoring_config_version, plan_version)
  - scoring_system.md §10 (snapshots are what make scores stable —
    difficulty change Wednesday must NOT retroactively rescore Tuesday)
  - scoring_system.md §12 (raw + normalized adherence; max_possible_penalty
    is the same loop with severity=1; cheap)

Invariants enforced here:
  1. `difficulty_snapshot` and `overrides_snapshot` are FROZEN — caller passes
     the values read from `users.difficulty` / `user_rule_overrides` at plan
     generation time. We never re-read them from the DB.
  2. `plan_version = sha256(rules_catalogue_version | difficulty_snapshot |
     overrides_snapshot)` — stable bytes for the same inputs (§10).
  3. `max_possible_penalty` is computed via the same multiplier stack with
     severity=1 for every rule — no severity functions invoked. Rewards are
     excluded (they would only lower net_penalty, never the worst case).
  4. `adherence_pct = clamp(1 - net_penalty / max_possible_penalty, 0, 1)`,
     where `net_penalty = penalty_total + reward_total` (signed, rewards
     are positive in score.py — so net_penalty is the user-visible "cost
     after rewards"; we negate to a positive cost for the ratio).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import UUID

from . import (
    CATEGORY_MULTIPLIER,
    CONFIG,
    DIFFICULTY_MULTIPLIER,
    HARD_SEVERITY_CAP,
    SCORING_CONFIG_VERSION,
    rule_index,
)
from .score import ScoreResult, score_plan

# ---------------------------------------------------------------------------
# plan_version hash (scoring_system.md §10)
# ---------------------------------------------------------------------------


def compute_plan_version(
    *,
    rules_catalogue_version: str,
    difficulty_snapshot: dict[str, str],
    overrides_snapshot: list[str],
) -> str:
    """Stable sha256 over the three snapshot inputs.

    Same inputs → same hash → audit trail can prove "this plan was scored
    under this exact configuration".
    """
    payload = {
        "rules_catalogue_version": rules_catalogue_version,
        "difficulty_snapshot": dict(sorted(difficulty_snapshot.items())),
        "overrides_snapshot": sorted(overrides_snapshot),
    }
    blob = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()


# ---------------------------------------------------------------------------
# Max-possible penalty (scoring_system.md §12)
# ---------------------------------------------------------------------------

_NON_SCALING: set[str] = set(CONFIG["non_scaling_rules"])


def _difficulty_mult(domain: str, rule_id: str, difficulty: dict[str, str]) -> float:
    if rule_id in _NON_SCALING:
        return 1.0
    level = difficulty.get(domain, "medium")
    return DIFFICULTY_MULTIPLIER.get(level, 1.0)


def compute_max_possible_penalty(
    *,
    difficulty_snapshot: dict[str, str],
    overrides_snapshot: list[str],
    dynamic_state: dict[str, float] | None = None,
) -> float:
    """Worst-case penalty for THIS plan's rule set under CURRENT diff/dyn.

    Same loop as score_plan, with:
      - severity = HARD_SEVERITY_CAP for hard rules (clamped value, §1.2)
      - severity = 1.0 for soft rules
      - preferences excluded (they only reduce net; max ignores rewards)
      - disabled overrides excluded from the universe
    """
    dynamic_state = dynamic_state or {}
    overrides = set(overrides_snapshot)
    total = 0.0

    for rid, entry in rule_index().items():
        if rid in overrides:
            continue
        tier = entry["tier"]
        if tier == "preferences":
            continue
        domain = entry["domain"]
        cat = CATEGORY_MULTIPLIER.get(domain, 1.0)
        diff = _difficulty_mult(domain, rid, difficulty_snapshot)
        dyn = dynamic_state.get(domain, 1.0)
        sev = HARD_SEVERITY_CAP if tier == "hard" else 1.0
        total += float(entry["base_penalty"]) * sev * cat * diff * dyn

    return total


# ---------------------------------------------------------------------------
# Snapshot builder
# ---------------------------------------------------------------------------


def build_scoring_snapshot(
    *,
    plan: Any,
    state: Any,
    difficulty_snapshot: dict[str, str],
    overrides_snapshot: list[str],
    dynamic_state: dict[str, float],
    dynamic_state_id: UUID,
    rules_catalogue_version: str,
) -> dict[str, Any]:
    """Produce the JSONB payload for `plans.scoring`.

    Caller must pass FROZEN snapshots (read once at plan-generation time).
    Returns a dict ready to write to the column. Use `json.dumps` only
    on the boundary; SQLAlchemy's JSONB column accepts a dict directly.
    """
    result: ScoreResult = score_plan(
        plan,
        state,
        difficulty=difficulty_snapshot,
        dynamic_state=dynamic_state,
    )

    # net_penalty is the signed total: penalty_total (negative) + reward_total
    # (positive). Per data_model.md §1.17 the column docs show "net_penalty:
    # raw, signed (negative when rewards exceed penalties)" — so we store
    # `result.total` directly.
    net_penalty = result.total

    # adherence_pct uses the magnitude of the post-reward cost.
    max_pen = compute_max_possible_penalty(
        difficulty_snapshot=difficulty_snapshot,
        overrides_snapshot=overrides_snapshot,
        dynamic_state=dynamic_state,
    )
    if max_pen > 0:
        # Clamp 0..1. A negative net (rewards win) → adherence = 1.0.
        cost = max(0.0, -net_penalty)  # net is signed; cost is positive penalty
        adherence_pct = max(0.0, min(1.0, 1.0 - cost / max_pen))
    else:
        adherence_pct = 1.0

    hard_violations = sum(1 for c in result.contributions if c.tier == "hard" and c.raw_signal > 0)
    soft_violations = sum(1 for c in result.contributions if c.tier == "soft" and c.raw_signal > 0)

    breakdown: list[dict[str, Any]] = []
    for c in result.contributions:
        if c.tier == "preferences":
            continue
        if c.raw_signal <= 0:
            continue
        entry = rule_index()[c.rule_id]
        domain = c.domain
        breakdown.append(
            {
                "rule_id": c.rule_id,
                "severity": c.raw_signal,
                "base_penalty": float(entry["base_penalty"]),
                "category_multiplier": CATEGORY_MULTIPLIER.get(domain, 1.0),
                "difficulty_multiplier": _difficulty_mult(
                    domain,
                    c.rule_id,
                    difficulty_snapshot,
                ),
                "dynamic_state_multiplier": dynamic_state.get(domain, 1.0),
                "penalty": -c.contribution,  # store positive-cost form
            }
        )

    plan_version = compute_plan_version(
        rules_catalogue_version=rules_catalogue_version,
        difficulty_snapshot=difficulty_snapshot,
        overrides_snapshot=overrides_snapshot,
    )

    return {
        "net_penalty": net_penalty,
        "max_possible_penalty": max_pen,
        "adherence_pct": adherence_pct,
        "hard_violations": hard_violations,
        "soft_violations": soft_violations,
        "rewards": result.reward_total,
        "breakdown": breakdown,
        "difficulty_snapshot": dict(difficulty_snapshot),
        "overrides_snapshot": list(overrides_snapshot),
        "dynamic_state_id": str(dynamic_state_id),
        "scoring_config_version": SCORING_CONFIG_VERSION,
        "plan_version": plan_version,
    }


__all__ = [
    "build_scoring_snapshot",
    "compute_max_possible_penalty",
    "compute_plan_version",
]
