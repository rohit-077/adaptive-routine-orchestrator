"""Execution Agent — micro-decisions during the day.

Spec: docs/architecture/agent_prompts.md §5, aro_pipeline.md §276.
Model: Groq Llama 3.1 8B Instant (free tier).
Temperature: 0.0 per §0 rule 5 (deterministic execution choices).
Output: ExecutionAction (kind + payload + optional reason).

Tasks: nudge_copy, partial_interpret, modify_route, tip_of_the_day.
"""

from __future__ import annotations

import json
import logging
import random
from typing import Any

from ..config import settings
from ..schemas import ExecutionAction
from ._retry import llm_retry

log = logging.getLogger(__name__)

_PROMPT_PATH = "api/prompts/execution.md"

_SYS_PROMPT = (
    "You are the Execution Agent for ARO. Your ONLY output is a single JSON "
    "object with fields kind, payload, reason. Do not write code, "
    "explanations, markdown, or prose. Do not wrap the JSON in fences. "
    "Output the raw JSON value and nothing else."
)


def _llm_client():
    if not settings.groq_api_key:
        return None
    try:
        from langchain_groq import ChatGroq
    except ImportError:
        log.warning("langchain-groq not installed; execution disabled")
        return None
    return ChatGroq(
        model="llama-3.1-8b-instant",
        api_key=settings.groq_api_key,
        temperature=0.0,
        model_kwargs={"response_format": {"type": "json_object"}},
    )


@llm_retry
def _invoke_json(client, user_msg: str) -> Any:
    from langchain_core.messages import HumanMessage, SystemMessage

    resp = client.invoke([SystemMessage(content=_SYS_PROMPT), HumanMessage(content=user_msg)])
    return json.loads(resp.content)


def _noop(reason: str) -> ExecutionAction:
    return ExecutionAction(kind="noop", payload={}, reason=reason)


_SHAPE_BY_TASK: dict[str, dict[str, Any]] = {
    "nudge_copy": {
        "kind": "nudge_copy",
        "payload": {"text": "Five-minute warm-up gets you started."},
        "reason": None,
    },
    "partial_interpret": {
        "kind": "partial_interpret",
        "payload": {"category": "low_time"},
        "reason": "user note mentions a meeting cut in",
    },
    "modify_route": {
        "kind": "modify_route",
        "payload": {"route": "escalate"},
        "reason": "breaks a hard constraint",
    },
}


def _ask(payload: dict[str, Any]) -> ExecutionAction:
    """Send one structured request to the model and coerce to ExecutionAction."""
    client = _llm_client()
    if client is None:
        return _noop("Groq unavailable")
    task = payload.get("task")
    shape = _SHAPE_BY_TASK.get(task or "")
    schema_hint = (
        f"OUTPUT SHAPE (follow this exactly, including the literal kind value):\n"
        f"{json.dumps(shape)}\n\n"
        if shape
        else ""
    )
    msg = (
        "Pick the action per the rules in your system prompt. Use ONLY the "
        f"literal kind '{task}' (or 'noop' if you cannot decide). Use the "
        "payload shape shown below — do not echo input data back.\n\n"
        f"{schema_hint}"
        f"DATA:\n{json.dumps(payload, default=str)}"
    )
    try:
        data = _invoke_json(client, msg)
        return ExecutionAction.model_validate(data)
    except Exception as exc:
        log.warning("execution call failed: %s", exc)
        return _noop(f"LLM error: {exc}")


# ---------------------------------------------------------------------------
# Public task entry points
# ---------------------------------------------------------------------------


def pick_nudge(
    *,
    block: dict[str, Any],
    patterns: list[dict[str, Any]] | None = None,
    template_bank: list[str] | None = None,
) -> ExecutionAction:
    """Pick one nudge line for an upcoming block. Falls back to neutral copy."""
    if not patterns:  # week-1 user — neutral fallback per rule #2
        if template_bank:
            return ExecutionAction(
                kind="nudge_copy",
                payload={"text": template_bank[0]},
                reason="week-1 neutral fallback",
            )
        return ExecutionAction(
            kind="nudge_copy",
            payload={"text": "Heads up — your next block starts soon."},
            reason="week-1 neutral fallback",
        )
    return _ask(
        {
            "task": "nudge_copy",
            "block": block,
            "patterns": patterns,
            "template_bank": template_bank or [],
        }
    )


def interpret_partial(
    *,
    block: dict[str, Any],
    user_note: str | None = None,
) -> ExecutionAction:
    """Classify a partial-completion note into one of four reason buckets."""
    return _ask(
        {
            "task": "partial_interpret",
            "block": block,
            "user_note": user_note,
        }
    )


def route_modify(
    *,
    block: dict[str, Any],
    patterns: list[dict[str, Any]] | None = None,
    breaks_hard_constraint: bool = False,
) -> ExecutionAction:
    """Decide local-edit vs Negotiator escalation for a Modify tap."""
    return _ask(
        {
            "task": "modify_route",
            "block": block,
            "patterns": patterns or [],
            "breaks_hard_constraint": breaks_hard_constraint,
        }
    )


def pick_tip_of_the_day(
    *,
    candidate_pool: list[str],
) -> ExecutionAction:
    """Uniform-random tip selection from a pre-filtered pool.

    Per agent_prompts.md §5: 'Pick uniformly at random from the pool.' The
    LLM offers no value over random.choice for a uniform pick, so this stays
    deterministic in code; LLM is bypassed.
    """
    if not candidate_pool:
        return _noop("empty candidate pool")
    return ExecutionAction(
        kind="tip_of_the_day",
        payload={"tip_id": random.choice(candidate_pool)},
        reason=None,
    )


__all__ = [
    "pick_nudge",
    "interpret_partial",
    "route_modify",
    "pick_tip_of_the_day",
]
