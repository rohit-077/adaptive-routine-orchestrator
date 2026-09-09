"""Reflection synthesis jobs — Mode B (patterns) + Mode C (dynamic state).

Spec: docs/architecture/agent_prompts.md §3.

These wrap the bare LLM calls in `api/agents/reflection.py` with the
server-side invariants the doc requires:

  Mode B:
    - Confidence drop below 0.3 → retire (rule 6 in synthesis prompt).
      We trust the LLM for `retired` IDs but also enforce on `updates`
      whose new confidence < 0.3.

  Mode C (the load-bearing guards live HERE, not in the LLM prompt):
    - Rule 5: never positive-adjust a domain whose check-in shows
      soreness ≥ 3 OR stress ≥ 3. Even if the LLM emits +0.4, we clamp
      to 0.0 and flip posture to "neutral".
    - Failure handling: on any exception or empty output, write
      reflection_failed=true and llm_adjust = {d: 0.0 for d in domains}.
      Per §3 "the rules base alone is a complete, valid multiplier set".

Persistence is intentionally NOT done here — the DB layer (api/db/models.py)
is still a stub. These functions return structured results; the caller
(scheduler tick or API endpoint) writes them. Same pattern the LangGraph
commit_node uses.
"""

from __future__ import annotations

import logging
from datetime import date as date_cls
from typing import Any
from uuid import UUID

from ..agents import reflection as reflection_agent
from ..schemas import (
    DomainStateAdjustment,
    PatternBatch,
    PatternUpdate,
)

log = logging.getLogger(__name__)

_RETIRE_THRESHOLD = 0.3  # §3 Mode B rule: confidence below this → retire
_GUARD_SORENESS = 3  # §3 Mode C rule 5
_GUARD_STRESS = 3  # §3 Mode C rule 5


# ---------------------------------------------------------------------------
# Mode B — pattern synthesis
# ---------------------------------------------------------------------------


def run_pattern_synthesis(
    *,
    user_id: UUID | str,
    completions: list[dict[str, Any]],
    checkins: list[dict[str, Any]],
    existing_patterns: list[dict[str, Any]] | None = None,
) -> PatternBatch:
    """Mode B nightly + post-checkin job.

    Returns a PatternBatch where any update whose new confidence falls below
    0.3 is moved into `retired` (server-side enforcement of §3 Mode B rule
    "confidence below 0.3 → retire" — the LLM may flag it via `retired`
    directly, but we don't rely on that).
    """
    batch = reflection_agent.synthesize_patterns(
        completions=completions,
        checkins=checkins,
        existing_patterns=existing_patterns or [],
    )

    # Server-side retire: any update that drops confidence below threshold.
    keep_updates: list[PatternUpdate] = []
    retired = list(batch.retired)
    for u in batch.updates:
        if u.confidence < _RETIRE_THRESHOLD:
            if u.id not in retired:
                retired.append(u.id)
        else:
            keep_updates.append(u)

    log.info(
        "Mode B for user=%s: new=%d updates=%d retired=%d",
        user_id,
        len(batch.new_patterns),
        len(keep_updates),
        len(retired),
    )
    return PatternBatch(
        new_patterns=batch.new_patterns,
        updates=keep_updates,
        retired=retired,
    )


# ---------------------------------------------------------------------------
# Mode C — daily dynamic-state synthesis
# ---------------------------------------------------------------------------


def _last_checkin_by_domain(
    checkins: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Return the most-recent checkin keyed by each domain it touched.

    Checkins are global (not per-domain) per data_model.md, but rule-5 cares
    about *this user's recent state* — soreness/stress signals apply to
    every domain on the same day. So we return the latest checkin once and
    let the guard look at it for any domain.
    """
    if not checkins:
        return {}
    latest = max(checkins, key=lambda c: str(c.get("checkin_date", "")))
    return {"_latest": latest}


def _apply_rule5_guard(
    adj: DomainStateAdjustment,
    latest_checkin: dict[str, Any] | None,
) -> DomainStateAdjustment:
    """§3 Mode C rule 5: clamp positive adjustments when the user is in a
    high-soreness or high-stress state. Pressure on a depleted user violates
    the compassion-bias direction the spec mandates."""
    if not latest_checkin or adj.adjustment <= 0.0:
        return adj
    soreness = latest_checkin.get("soreness")
    stress = latest_checkin.get("stress")
    triggers = []
    if soreness is not None and int(soreness) >= _GUARD_SORENESS:
        triggers.append(f"soreness_{soreness}")
    if stress is not None and int(stress) >= _GUARD_STRESS:
        triggers.append(f"stress_{stress}")
    if not triggers:
        return adj
    log.info(
        "Mode C rule-5 guard fired on domain=%s: clamping +%.2f → 0.0 (%s)",
        adj.domain,
        adj.adjustment,
        ",".join(triggers),
    )
    rationale = f"Rule 5 guard: positive adjustment blocked due to {', '.join(triggers)}."
    return adj.model_copy(
        update={
            "adjustment": 0.0,
            "posture": "neutral",
            "rationale": rationale,
            "signals": list(adj.signals) + triggers,
        }
    )


def run_state_synthesis(
    *,
    user_id: UUID | str,
    state_date: date_cls,
    domains: list[str],
    checkins: list[dict[str, Any]],
    completions: list[dict[str, Any]],
    rules_base: dict[str, float],
    reflections: list[dict[str, Any]] | None = None,
    recent_patterns: list[dict[str, Any]] | None = None,
    triggers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Mode C daily job. Returns a DynamicState-shaped dict ready to write.

    Output shape (matches schemas.DynamicState fields directly):
      {
        "state_date": date,
        "rules_base": {domain: float, ...},
        "llm_adjust": {domain: float, ...},
        "posture":    {domain: "compassion"|"neutral"|"pressure", ...},
        "rationale":  {domain: str, ...},
        "signals":    {domain: [str, ...], ...},
        "reflection_failed": bool,
      }
    On any failure, returns zero-adjust for every requested domain with
    `reflection_failed=true` per §3 failure handling.
    """

    def _failed_payload() -> dict[str, Any]:
        return {
            "state_date": state_date,
            "rules_base": dict(rules_base),
            "llm_adjust": {d: 0.0 for d in domains},
            "posture": {d: "neutral" for d in domains},
            "rationale": {d: "Reflection synthesis failed; rules-base only." for d in domains},
            "signals": {d: [] for d in domains},
            "triggers": list(triggers or []),
            "reflection_failed": True,
        }

    try:
        adjustments = reflection_agent.synthesize_state(
            domains=domains,
            checkins=checkins,
            completions=completions,
            rules_base=rules_base,
            reflections=reflections or [],
            recent_patterns=recent_patterns or [],
        )
    except Exception as exc:
        log.warning("Mode C call raised: %s", exc)
        return _failed_payload()

    if not adjustments:
        log.warning("Mode C returned empty adjustments for user=%s", user_id)
        return _failed_payload()

    # Apply rule-5 server-side guard to every row.
    last_ck = _last_checkin_by_domain(checkins).get("_latest")
    guarded = [_apply_rule5_guard(a, last_ck) for a in adjustments]

    out: dict[str, Any] = {
        "state_date": state_date,
        "rules_base": dict(rules_base),
        "llm_adjust": {},
        "posture": {},
        "rationale": {},
        "signals": {},
        "triggers": list(triggers or []),
        "reflection_failed": False,
    }
    for a in guarded:
        out["llm_adjust"][a.domain] = a.adjustment
        out["posture"][a.domain] = a.posture
        out["rationale"][a.domain] = a.rationale
        out["signals"][a.domain] = list(a.signals)

    # Ensure every requested domain has a row (defense in depth — the agent
    # already fills missing with neutral, but the dict layout requires it).
    for d in domains:
        if d not in out["llm_adjust"]:
            out["llm_adjust"][d] = 0.0
            out["posture"][d] = "neutral"
            out["rationale"][d] = "Insufficient signal in last 7 days."
            out["signals"][d] = []

    log.info(
        "Mode C for user=%s domains=%d failed=%s",
        user_id,
        len(domains),
        out["reflection_failed"],
    )
    return out


__all__ = ["run_pattern_synthesis", "run_state_synthesis"]
