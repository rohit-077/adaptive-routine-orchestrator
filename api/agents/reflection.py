"""Reflection Agent — pattern synthesis (Mode B) + state synthesis (Mode C).

Spec: docs/architecture/agent_prompts.md §3, aro_pipeline.md §276.
Model: Gemini 2.5 Flash (free tier per agent_prompts.md §3).
Temperature 0.4 per §0 rule 5.

Mode A (retrieval) is a Pinecone query, not an LLM call — handled elsewhere
(api/retrieval/, when wired). Modes B and C live here.

Mode B output: PatternBatch (new_patterns, updates, retired).
Mode C output: list[DomainStateAdjustment], one per active domain.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..config import settings
from ..schemas import (
    DomainStateAdjustment,
    Pattern,
    PatternBatch,
    PatternUpdate,
)
from ._retry import llm_retry

log = logging.getLogger(__name__)

_PROMPT_PATH = "api/prompts/reflection.md"

_SYS_PROMPT = (
    "You are the Reflection Agent for ARO. Your ONLY output is a single JSON "
    "object matching the schema for the requested mode in the user message. "
    "Do not write code, explanations, markdown, or prose. Do not wrap the "
    "JSON in fences. Output the raw JSON value and nothing else."
)


def _llm_client():
    """Lazy-load Gemini 2.5 Flash; return None if no API key."""
    if not settings.google_api_key:
        return None
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError:
        log.warning("langchain-google-genai not installed; reflection disabled")
        return None
    # Temperature 0.4 per agent_prompts.md §0 rule 5.
    return ChatGoogleGenerativeAI(
        model="gemini-2.5-flash",
        google_api_key=settings.google_api_key,
        temperature=0.4,
    )


@llm_retry
def _invoke_json(client, user_msg: str) -> Any:
    from langchain_core.messages import HumanMessage, SystemMessage

    from ..services import observability as obs

    with obs.generation(
        "reflection.invoke",
        model="gemini-2.5-flash",
        input={"system": _SYS_PROMPT[:200], "user_chars": len(user_msg)},
        metadata={"provider": "google", "agent": "reflection"},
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


def _strip_fence(text: str) -> str:
    t = text.strip()
    if "```" in t:
        first = t.find("```")
        rest = t[first + 3 :]
        if "\n" in rest:
            rest = rest.split("\n", 1)[1]
        end = rest.find("```")
        if end != -1:
            return rest[:end].strip()
    i = t.find("{")
    j = t.rfind("}")
    if i != -1 and j > i:
        return t[i : j + 1].strip()
    return t


# ---------------------------------------------------------------------------
# Mode B — Pattern synthesis
# ---------------------------------------------------------------------------


def synthesize_patterns(
    *,
    completions: list[dict[str, Any]],
    checkins: list[dict[str, Any]],
    existing_patterns: list[dict[str, Any]] | None = None,
) -> PatternBatch:
    """Mode B: read 14d events + checkins, distil durable patterns."""
    client = _llm_client()
    if client is None:
        log.info("reflection (Mode B): Gemini unavailable; returning empty batch")
        return PatternBatch()

    payload = {
        "mode": "synthesis",
        "completions": completions,
        "checkins": checkins,
        "existing_patterns": existing_patterns or [],
    }
    schema_example = {
        "new_patterns": [
            {
                "text": "Skips workouts scheduled after 20:00 (3/3 events).",
                "evidence_ids": ["t1", "t2", "t3"],
                "confidence": 1.0,
                "domains": ["fitness"],
            }
        ],
        "updates": [{"id": "existing_pattern_id", "confidence": 0.8, "evidence_ids": ["t4"]}],
        "retired": ["pattern_id_below_0_3"],
    }
    msg = (
        "Run Mode B (pattern synthesis). Apply the rules from your system "
        "prompt. Use ONLY the field names shown in the OUTPUT SHAPE — `text` "
        "(NOT `description`), `confidence` is a float in [0, 1] (NOT a "
        "string like 'high'), `domains` is a list of domain ids.\n\n"
        f"OUTPUT SHAPE (follow this exactly):\n{json.dumps(schema_example)}\n\n"
        f"DATA:\n{json.dumps(payload, default=str)}"
    )
    try:
        data = _invoke_json(client, msg)
    except Exception as exc:
        log.warning("Mode B call failed: %s", exc)
        return PatternBatch()

    new_patterns: list[Pattern] = []
    for p in data.get("new_patterns", []) if isinstance(data, dict) else []:
        try:
            new_patterns.append(Pattern.model_validate(p))
        except Exception as exc:
            log.warning("drop invalid pattern: %s | %s", p, exc)

    updates: list[PatternUpdate] = []
    for u in data.get("updates", []) if isinstance(data, dict) else []:
        try:
            updates.append(PatternUpdate.model_validate(u))
        except Exception as exc:
            log.warning("drop invalid pattern update: %s | %s", u, exc)

    retired = list(data.get("retired", []) if isinstance(data, dict) else [])
    return PatternBatch(new_patterns=new_patterns, updates=updates, retired=retired)


# ---------------------------------------------------------------------------
# Mode C — State synthesis (per-domain adjustment for dynamic_state)
# ---------------------------------------------------------------------------


def synthesize_state(
    *,
    domains: list[str],
    checkins: list[dict[str, Any]],
    completions: list[dict[str, Any]],
    rules_base: dict[str, float],
    reflections: list[dict[str, Any]] | None = None,
    recent_patterns: list[dict[str, Any]] | None = None,
) -> list[DomainStateAdjustment]:
    """Mode C: per-domain adjustment in [-0.5, +0.5] for dynamic_state.

    On any failure, returns neutral adjustments (0.0) for every domain — the
    rules_base alone is a complete, valid multiplier set per agent_prompts.md
    §3 Mode C failure handling.
    """

    def _neutral_all() -> list[DomainStateAdjustment]:
        return [
            DomainStateAdjustment(
                domain=d,
                adjustment=0.0,
                posture="neutral",
                rationale="Insufficient signal in last 7 days.",
                signals=[],
            )
            for d in domains  # type: ignore[arg-type]
        ]

    client = _llm_client()
    if client is None:
        log.info("reflection (Mode C): Gemini unavailable; emitting neutrals")
        return _neutral_all()

    payload = {
        "mode": "state_synthesis",
        "domains": domains,
        "checkins": checkins,
        "completions": completions,
        "rules_base": rules_base,
        "reflections": reflections or [],
        "recent_patterns": recent_patterns or [],
    }
    msg = (
        "Run Mode C (state synthesis). Apply direction rules 1-5 from your "
        "system prompt. Return ONE JSON object: "
        '{"adjustments": [{"domain": str, "adjustment": float in [-0.5, 0.5], '
        '"posture": "compassion|neutral|pressure", "rationale": str, '
        '"signals": [str, ...]}, ...]}\n\n'
        f"DATA:\n{json.dumps(payload, default=str)}"
    )
    try:
        data = _invoke_json(client, msg)
    except Exception as exc:
        log.warning("Mode C call failed: %s", exc)
        return _neutral_all()

    rows = data.get("adjustments", []) if isinstance(data, dict) else []
    out: list[DomainStateAdjustment] = []
    for r in rows:
        # Clamp adjustment server-side per spec.
        adj = max(-0.5, min(0.5, float(r.get("adjustment", 0.0))))
        try:
            out.append(
                DomainStateAdjustment(
                    domain=r["domain"],
                    adjustment=adj,
                    posture=r.get("posture", "neutral"),
                    rationale=r.get("rationale", ""),
                    signals=list(r.get("signals", [])),
                )
            )
        except Exception as exc:
            log.warning("drop invalid adjustment row: %s | %s", r, exc)

    # Ensure every requested domain has a row; fill missing with neutral.
    seen = {a.domain for a in out}
    for d in domains:
        if d not in seen:
            out.append(
                DomainStateAdjustment(
                    domain=d,
                    adjustment=0.0,
                    posture="neutral",  # type: ignore[arg-type]
                    rationale="Insufficient signal in last 7 days.",
                    signals=[],
                )
            )
    return out


__all__ = ["synthesize_patterns", "synthesize_state"]
