"""Constraint Agent — evaluate a Plan against the rule registry, emit ScoredViolation[].

Split (see docs/architecture/agent_prompts.md §2):
  - Deterministic: severity functions in api/scoring/severity.py score 47 of 51
    structural rules. Math: penalty = base × sev × category × difficulty × dynamic
    (hard severity capped at HARD_SEVERITY_CAP).
  - LLM (Groq Llama 3.1 8B Instant per agent_prompts.md §2): scores
    `enforcement.kind == "custom"` rules and writes one-line `detail` strings on
    every violation. Tight scope keeps the 8B model adequate.

The LLM path is optional — if `groq_api_key` is unset or `enrich=False`, the
agent returns deterministic results with a templated detail string.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from ..config import settings
from ..schemas import ScoredViolation
from ..scoring import (
    CATEGORY_MULTIPLIER,
    CONFIG,
    DIFFICULTY_MULTIPLIER,
    HARD_SEVERITY_CAP,
    rule_index,
)
from ..scoring import severity as _sev
from ._retry import llm_retry

log = logging.getLogger(__name__)

_NON_SCALING: set[str] = set(CONFIG["non_scaling_rules"])
_PROMPT_PATH = "api/prompts/constraint.md"


# ---------------------------------------------------------------------------
# Deterministic evaluation
# ---------------------------------------------------------------------------


@dataclass
class _RuleHit:
    rule_id: str
    tier: str  # hard | soft
    domain: str
    severity: float  # raw signal in [0, ∞) for hard, [0,1] for soft
    block_index: int | None
    base_penalty: float
    category_multiplier: float
    difficulty_multiplier: float
    dynamic_state_multiplier: float
    penalty: float  # positive number (the magnitude)


def _difficulty_mult(domain: str, rule_id: str, difficulty: dict[str, str]) -> float:
    if rule_id in _NON_SCALING:
        return 1.0
    level = difficulty.get(domain, "medium")
    return DIFFICULTY_MULTIPLIER.get(level, 1.0)


def _eval_rule_with_locator(
    plan: Any, entry: dict[str, Any], state: Any
) -> tuple[float, int | None]:
    """Run severity fn at plan-level and per-block; return (max_signal, block_idx).

    block_idx is None when the plan-level call produces the max (or there are
    no blocks). Otherwise it's the 0-based index of the worst block.
    """
    fn_name = entry.get("severity_function") or entry.get("satisfaction_function")
    fn = (
        _sev.get_severity(fn_name)
        if entry["tier"] in ("hard", "soft")
        else _sev.get_satisfaction(fn_name)
    )

    plan_signal = max(0.0, float(fn(plan, None, state)))
    best_signal = plan_signal
    best_idx: int | None = None

    for i, b in enumerate(getattr(plan, "blocks", []) or []):
        s = max(0.0, float(fn(plan, b, state)))
        if s > best_signal:
            best_signal = s
            best_idx = i
    return best_signal, best_idx


def _evaluate_deterministic(
    plan: Any,
    state: Any,
    difficulty: dict[str, str],
    dynamic_state: dict[str, float],
) -> list[_RuleHit]:
    hits: list[_RuleHit] = []
    for rid, entry in rule_index().items():
        tier = entry["tier"]
        if tier == "preferences":
            continue  # rewards are not violations
        # Custom rules go to LLM, not the deterministic path.
        kind = (entry.get("enforcement") or {}).get("kind")
        if kind == "custom":
            continue

        domain = entry["domain"]
        signal, block_idx = _eval_rule_with_locator(plan, entry, state)
        if signal <= 0.0:
            continue

        cat = CATEGORY_MULTIPLIER.get(domain, 1.0)
        diff = _difficulty_mult(domain, rid, difficulty)
        dyn = dynamic_state.get(domain, 1.0)
        base = float(entry["base_penalty"])

        sev = min(signal, HARD_SEVERITY_CAP) if tier == "hard" else min(signal, 1.0)
        penalty = base * sev * cat * diff * dyn

        hits.append(
            _RuleHit(
                rule_id=rid,
                tier=tier,
                domain=domain,
                severity=sev,
                block_index=block_idx,
                base_penalty=base,
                category_multiplier=cat,
                difficulty_multiplier=diff,
                dynamic_state_multiplier=dyn,
                penalty=penalty,
            )
        )
    return hits


# ---------------------------------------------------------------------------
# LLM layer (Gemini 2.5 Flash)
# ---------------------------------------------------------------------------

_SYS_PROMPT = (
    "You are the Constraint Agent for ARO. Your ONLY output is a single JSON "
    "value matching the schema in the user message. Do not write code, "
    "explanations, markdown, or prose. Do not wrap the JSON in fences. "
    "Output the raw JSON value and nothing else."
)


def _llm_client():
    """Lazy-load Groq Llama 3.1 8B Instant; return None if no API key.

    Uses Groq's JSON-object response format so the 8B model returns parseable
    JSON instead of code/prose (observed failure mode at temp=0).
    """
    if not settings.groq_api_key:
        return None
    try:
        from langchain_groq import ChatGroq
    except ImportError:
        log.warning("langchain-groq not installed; LLM enrichment disabled")
        return None
    # Temperature 0.0 per agent_prompts.md §0 rule 5 (Constraint = deterministic).
    return ChatGroq(
        model="llama-3.1-8b-instant",
        api_key=settings.groq_api_key,
        temperature=0.0,
        model_kwargs={"response_format": {"type": "json_object"}},
    )


@llm_retry
def _invoke_json(client, user_msg: str) -> Any:
    """Send system+user messages, parse JSON from response."""
    from langchain_core.messages import HumanMessage, SystemMessage

    from ..services import observability as obs

    with obs.generation(
        "constraint.invoke",
        model="llama-3.1-8b-instant",
        input={"system": _SYS_PROMPT[:200], "user_chars": len(user_msg)},
        metadata={"provider": "groq", "agent": "constraint"},
    ) as gen:
        resp = client.invoke([SystemMessage(content=_SYS_PROMPT), HumanMessage(content=user_msg)])
        usage = getattr(resp, "usage_metadata", None) or {}
        if usage:
            gen.update(
                metadata={
                    "usage": {
                        "input": usage.get("input_tokens"),
                        "output": usage.get("output_tokens"),
                        "total": usage.get("total_tokens"),
                    }
                }
            )
        gen.update(output={"chars": len(resp.content or "")})
        return json.loads(_strip_fence(resp.content))


def _block_brief(plan: Any) -> list[dict[str, Any]]:
    out = []
    for i, b in enumerate(getattr(plan, "blocks", []) or []):
        out.append(
            {
                "i": i,
                "kind": getattr(b, "kind", None),
                "title": getattr(b, "title", None),
                "start": str(getattr(b, "start", "")),
                "end": str(getattr(b, "end", "")),
                "intensity": getattr(b, "intensity", None),
            }
        )
    return out


def _score_custom_rules(
    plan: Any,
    custom_entries: list[dict[str, Any]],
    difficulty: dict[str, str],
    dynamic_state: dict[str, float],
) -> list[_RuleHit]:
    if not custom_entries:
        return []
    client = _llm_client()
    if client is None:
        log.info(
            "custom rules present but Groq unavailable; skipping %d rules", len(custom_entries)
        )
        return []

    payload = {
        "blocks": _block_brief(plan),
        "rules": [
            {
                "rule_id": e["rule_id"],
                "tier": e["tier"],
                "domain": e["domain"],
                "text": e.get("text", ""),
                "rationale": e.get("rationale", ""),
            }
            for e in custom_entries
        ],
    }
    msg = (
        "Score these custom rules against the plan. Return JSON object: "
        '{"results": [{"rule_id": str, "severity": float in [0,1], '
        '"block_index": int|null}, ...]}\n\n'
        f"PLAN+RULES:\n{json.dumps(payload)}"
    )
    try:
        data = _invoke_json(client, msg)
        results = data.get("results", []) if isinstance(data, dict) else data
    except Exception as exc:
        log.warning("custom-rule scoring failed: %s", exc)
        return []

    by_id = {e["rule_id"]: e for e in custom_entries}
    hits: list[_RuleHit] = []
    for r in results:
        rid = r.get("rule_id")
        entry = by_id.get(rid)
        if not entry:
            continue
        sev_raw = float(r.get("severity") or 0.0)
        if sev_raw <= 0.0:
            continue
        domain = entry["domain"]
        tier = entry["tier"]
        cat = CATEGORY_MULTIPLIER.get(domain, 1.0)
        diff = _difficulty_mult(domain, rid, difficulty)
        dyn = dynamic_state.get(domain, 1.0)
        base = float(entry["base_penalty"])
        sev = min(sev_raw, HARD_SEVERITY_CAP) if tier == "hard" else min(sev_raw, 1.0)
        hits.append(
            _RuleHit(
                rule_id=rid,
                tier=tier,
                domain=domain,
                severity=sev,
                block_index=r.get("block_index"),
                base_penalty=base,
                category_multiplier=cat,
                difficulty_multiplier=diff,
                dynamic_state_multiplier=dyn,
                penalty=base * sev * cat * diff * dyn,
            )
        )
    return hits


def _enrich_details(plan: Any, hits: list[_RuleHit]) -> dict[str, str]:
    """Return rule_id → one-line detail string. Empty dict if Groq unavailable."""
    if not hits:
        return {}
    client = _llm_client()
    if client is None:
        return {}

    rule_meta = rule_index()
    payload = {
        "blocks": _block_brief(plan),
        "violations": [
            {
                "rule_id": h.rule_id,
                "tier": h.tier,
                "domain": h.domain,
                "severity": h.severity,
                "block_index": h.block_index,
                "rule_text": rule_meta.get(h.rule_id, {}).get("text", ""),
            }
            for h in hits
        ],
    }
    msg = (
        "For each violation, write ONE short sentence (<=18 words) the user "
        "will see, in plain second person. No advice, no alternatives. "
        'Return JSON object: {"results": [{"rule_id": str, "detail": str}, ...]}\n\n'
        f"DATA:\n{json.dumps(payload)}"
    )
    try:
        data = _invoke_json(client, msg)
        results = data.get("results", []) if isinstance(data, dict) else data
    except Exception as exc:
        log.warning("detail enrichment failed: %s", exc)
        return {}
    return {r["rule_id"]: r["detail"] for r in results if r.get("rule_id") and r.get("detail")}


def _strip_fence(text: str) -> str:
    """Extract JSON array/object from an LLM response.

    Handles three shapes Groq Llama 3.1 8B is observed to return:
      1. Raw JSON.
      2. ```json ... ``` fenced JSON, possibly with trailing prose after the
         closing fence.
      3. JSON embedded in prose with no fence.
    Strategy: prefer the content between the first fence pair; otherwise
    slice from the first '[' or '{' to its matching close.
    """
    t = text.strip()
    # Fenced — take content between first ``` and next ```.
    if "```" in t:
        first = t.find("```")
        rest = t[first + 3 :]
        # Skip optional language tag on the same line.
        if "\n" in rest:
            rest = rest.split("\n", 1)[1]
        end = rest.find("```")
        if end != -1:
            return rest[:end].strip()
    # Unfenced — slice the first JSON value.
    for opener, closer in (("[", "]"), ("{", "}")):
        i = t.find(opener)
        j = t.rfind(closer)
        if i != -1 and j > i:
            return t[i : j + 1].strip()
    return t


# ---------------------------------------------------------------------------
# Public entry
# ---------------------------------------------------------------------------


def _templated_detail(h: _RuleHit) -> str:
    where = f" (block {h.block_index})" if h.block_index is not None else ""
    return f"{h.rule_id}{where}: severity {h.severity:.2f}"


def evaluate_plan(
    plan: Any,
    state: Any,
    *,
    difficulty: dict[str, str] | None = None,
    dynamic_state: dict[str, float] | None = None,
    enrich: bool = True,
) -> list[ScoredViolation]:
    """Return ScoredViolation[] for `plan`.

    Args:
      plan: Plan-shaped object (`.blocks` iterable of Block).
      state: SeveritySignal-like; passed through to severity fns.
      difficulty: per-domain "easy"|"medium"|"hard" (default "medium").
      dynamic_state: per-domain multiplier in [0.5, 2.0] (default 1.0).
      enrich: if True and GROQ_API_KEY set, call Llama 3.1 8B Instant for
              detail strings and custom-rule scoring. False = pure
              deterministic + templated.
    """
    difficulty = difficulty or {}
    dynamic_state = dynamic_state or {}

    det_hits = _evaluate_deterministic(plan, state, difficulty, dynamic_state)

    # Per agent_prompts.md §2 rule 6: enforcement.kind=="custom" with spec==null
    # is advisory — Planner already factored it; do NOT emit a violation.
    # Only score custom rules that supply a non-null spec.
    custom_entries = [
        e
        for e in rule_index().values()
        if (e.get("enforcement") or {}).get("kind") == "custom"
        and (e.get("enforcement") or {}).get("spec") is not None
        and e["tier"] in ("hard", "soft")
    ]
    custom_hits = (
        _score_custom_rules(plan, custom_entries, difficulty, dynamic_state) if enrich else []
    )

    hits = det_hits + custom_hits
    details = _enrich_details(plan, hits) if enrich else {}

    out: list[ScoredViolation] = []
    for h in hits:
        out.append(
            ScoredViolation(
                source=f"rule_{h.tier}",  # rule_hard | rule_soft
                rule_id=h.rule_id,
                block_index=h.block_index,
                severity=h.severity,
                base_penalty=h.base_penalty,
                category_multiplier=h.category_multiplier,
                difficulty_multiplier=h.difficulty_multiplier,
                dynamic_state_multiplier=h.dynamic_state_multiplier,
                penalty=h.penalty,
                detail=details.get(h.rule_id) or _templated_detail(h),
            )
        )
    # Stable order: hard first (by penalty desc), then soft (by penalty desc).
    out.sort(key=lambda v: (0 if v.source == "rule_hard" else 1, -v.penalty))
    return out


__all__ = ["evaluate_plan"]
