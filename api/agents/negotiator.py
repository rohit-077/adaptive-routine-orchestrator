"""Negotiator Agent — propose ranked alternatives when hard rules break.

Spec: docs/architecture/agent_prompts.md §4, aro_pipeline.md §251 / §276.
Model: Groq Llama 3.3 70B Versatile, temperature 0.5 (per §0 rule 5 + §4).
Output: NegotiationTurn (data_model.md §4) with the alternatives bundled in
`output: dict`.

This module is the LLM-call layer only. Deterministic re-scoring of each
alternative (apply moves -> re-validate -> score_plan) belongs to the LangGraph
node that drives this agent (build order step 4 in agent_prompts.md §10).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..config import settings
from ..schemas import NegotiationTurn, ScoredViolation
from ._retry import llm_retry

log = logging.getLogger(__name__)

_PROMPT_PATH = "api/prompts/negotiator.md"
_MAX_TURNS = 4

_SYS_PROMPT = (
    "You are the Negotiator Agent for ARO. Your ONLY output is a single JSON "
    "object matching the schema in the user message. Do not write code, "
    "explanations, markdown, or prose. Do not wrap the JSON in fences. "
    "Output the raw JSON value and nothing else."
)


def _llm_client():
    """Lazy-load Groq Llama 3.3 70B Versatile; return None if no API key."""
    if not settings.groq_api_key:
        return None
    try:
        from langchain_groq import ChatGroq
    except ImportError:
        log.warning("langchain-groq not installed; negotiator disabled")
        return None
    return ChatGroq(
        model="llama-3.3-70b-versatile",
        api_key=settings.groq_api_key,
        temperature=0.5,
        model_kwargs={"response_format": {"type": "json_object"}},
    )


@llm_retry
def _invoke_json(client, user_msg: str) -> Any:
    from langchain_core.messages import HumanMessage, SystemMessage

    from ..services import observability as obs

    with obs.generation(
        "negotiator.invoke",
        model="llama-3.3-70b-versatile",
        input={"system": _SYS_PROMPT[:200], "user_chars": len(user_msg)},
        metadata={"provider": "groq", "agent": "negotiator"},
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
            }
        )
    return out


def _violation_brief(v: ScoredViolation) -> dict[str, Any]:
    return {
        "rule_id": v.rule_id,
        "source": v.source,
        "block_index": v.block_index,
        "severity": round(v.severity, 3),
        "penalty": round(v.penalty, 2),
        "detail": v.detail,
    }


def negotiate(
    plan: Any,
    violations: list[ScoredViolation],
    *,
    patterns: list[dict[str, Any]] | None = None,
    user_note: str | None = None,
    turn_number: int = 1,
) -> NegotiationTurn:
    """Run one negotiation turn.

    Args:
      plan: Plan-shaped object (`.blocks`).
      violations: ScoredViolation[] from the Constraint Agent.
      patterns: optional [{id, text, confidence}, ...]; [] for week-1 users.
      user_note: free-text override; if present, treated as a hard constraint.
      turn_number: 1..4. Turn 4 + remaining hard => status="escalate".

    Returns NegotiationTurn(iteration=turn_number, agent="negotiator",
    output={alternatives, status, notes}).
    """
    if turn_number < 1 or turn_number > _MAX_TURNS:
        raise ValueError(f"turn_number must be in 1..{_MAX_TURNS}")

    client = _llm_client()
    if client is None:
        return NegotiationTurn(
            iteration=turn_number,
            agent="negotiator",
            output={
                "alternatives": [],
                "status": "escalate",
                "notes": "Groq unavailable; cannot propose alternatives.",
            },
        )

    payload = {
        "current_plan": {"blocks": _block_brief(plan)},
        "violations": [_violation_brief(v) for v in violations],
        "patterns": patterns or [],
        "user_note": user_note,
        "turn_number": turn_number,
        "max_turns": _MAX_TURNS,
    }
    schema_example = {
        "alternatives": [
            {
                "moves": [
                    {"op": "move", "block_index": 0, "new_start": "07:00", "new_end": "08:00"},
                    {
                        "op": "add",
                        "kind": "deep_work",
                        "start": "09:00",
                        "end": "10:30",
                        "title": "Top task",
                        "goal_id": None,
                    },
                    {"op": "drop", "block_index": 3},
                ],
                "projected_violations": ["sleep_winddown_block"],
                "historical_completion": 0.71,
                "tradeoff": "Loses the 8pm meditation slot.",
                "rationale": "Pattern p7: late workouts skipped 82% of days.",
            }
        ],
        "status": "resolved",
        "notes": None,
    }
    msg = (
        "Resolve the violations on the current plan. Produce 2-3 ranked "
        "alternatives. Each alternative MUST be a delta over the current "
        "plan, NOT a fully reconstructed plan. Use ONLY these fields per "
        "alternative: moves, projected_violations, historical_completion, "
        "tradeoff, rationale (plus optional override_reason, sleep_breach). "
        "Do NOT emit a 'blocks' array, 'score', or 'rank'. Respect the "
        "sleep_protected hard invariant.\n\n"
        f"OUTPUT SHAPE (follow this exactly):\n{json.dumps(schema_example)}\n\n"
        f"DATA:\n{json.dumps(payload)}"
    )

    try:
        data = _invoke_json(client, msg)
    except Exception as exc:
        log.warning("negotiator call failed: %s", exc)
        return NegotiationTurn(
            iteration=turn_number,
            agent="negotiator",
            output={"alternatives": [], "status": "escalate", "notes": f"LLM error: {exc}"},
        )

    alternatives = data.get("alternatives", []) if isinstance(data, dict) else []
    status = data.get("status") if isinstance(data, dict) else None
    if status not in ("resolved", "escalate"):
        # Fall back: any hard-tier violations remaining at turn 4 = escalate.
        any_hard = any(v.source == "rule_hard" for v in violations)
        status = "escalate" if (turn_number >= _MAX_TURNS and any_hard) else "resolved"

    return NegotiationTurn(
        iteration=turn_number,
        agent="negotiator",
        output={
            "alternatives": alternatives,
            "status": status,
            "notes": data.get("notes") if isinstance(data, dict) else None,
        },
    )


__all__ = ["negotiate"]
