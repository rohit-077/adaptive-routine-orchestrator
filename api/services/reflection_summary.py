"""Post-reflection summary generator.

Takes a freshly-submitted checkin + the plan it referenced, produces:
  - per-block: penalty (deterministic), why (LLM), suggestion (LLM)
  - overall: total penalty (sum), motivation message + top suggestions (LLM)

The penalty model here is SELF-REPORTED (derived from the user's 0-10 task
scores) — not the system's rule-based penalty, which is plan-level and
doesn't map cleanly to individual blocks. Scoring rationale:
  score 0  (skipped)      → penalty 10
  score 1-4 (underperformed) → penalty (10 - score)
  score 5-7 (limited)       → penalty (10 - score) * 0.5
  score 8-10 (optimal)      → penalty 0

One LLM call returns the narrative. Falls back to deterministic templates
when the LLM is unavailable so the endpoint never 503s.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..config import settings

log = logging.getLogger(__name__)


def task_penalty(score: int | None) -> float:
    if score is None:
        return 0.0
    if score <= 0:
        return 10.0
    if score <= 4:
        return float(10 - score)
    if score <= 7:
        return round((10 - score) * 0.5, 2)
    return 0.0


def _bucket(score: int) -> str:
    if score <= 0:
        return "skipped"
    if score <= 4:
        return "underperformed"
    if score <= 7:
        return "limited"
    return "optimal"


def _client():
    """Use the same Azure mini deployment the chat assistant uses — fastest
    available, structured output supported."""
    try:
        from langchain_openai import AzureChatOpenAI
    except ImportError:
        return None
    if (
        settings.azure_openai_mini_api_key
        and settings.azure_openai_mini_endpoint
        and settings.azure_openai_mini_deployment
    ):
        return AzureChatOpenAI(
            azure_endpoint=settings.azure_openai_mini_endpoint,
            azure_deployment=settings.azure_openai_mini_deployment,
            api_version=settings.azure_openai_mini_api_version,
            api_key=settings.azure_openai_mini_api_key,
            temperature=0.4,
            max_tokens=1200,
            model_kwargs={"response_format": {"type": "json_object"}},
        )
    if (
        settings.azure_openai_api_key
        and settings.azure_openai_endpoint
        and settings.azure_openai_deployment
    ):
        return AzureChatOpenAI(
            azure_endpoint=settings.azure_openai_endpoint,
            azure_deployment=settings.azure_openai_deployment,
            api_version=settings.azure_openai_api_version,
            api_key=settings.azure_openai_api_key,
            temperature=0.4,
            max_tokens=1200,
            model_kwargs={"response_format": {"type": "json_object"}},
        )
    return None


_SYS_PROMPT = (
    "You are ARO's reflection-summary writer. Given a user's end-of-day "
    "self-ratings on each task, plus their reason tags and notes, produce a "
    "warm but honest debrief. Stay concrete: cite the user's own tags. "
    "Don't lecture. Don't moralise. Output JSON only, matching the schema in "
    "the user message exactly."
)


def _fallback(per_block_inputs: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic narrative used when the LLM is unconfigured."""
    out_blocks = []
    for b in per_block_inputs:
        bucket = _bucket(int(b.get("score", 5)))
        if bucket == "skipped":
            why = "This one didn't happen today."
            sug = "Pick the smallest version of this task you'd reliably complete tomorrow."
        elif bucket == "underperformed":
            why = "It went below where you wanted."
            sug = "Identify the one biggest blocker from your tags and remove it tomorrow."
        elif bucket == "limited":
            why = "You held back here."
            sug = "Aim for one notch better next time — small upgrade, not a leap."
        else:
            why = "Solid execution."
            sug = "Repeat what worked; consider raising the bar slightly."
        out_blocks.append({"block_id": b["block_id"], "why": why, "suggestion": sug})
    return {
        "per_block": out_blocks,
        "overall": {
            "motivation": (
                "Showing up to reflect is the work. Patterns only emerge from days like this."
            ),
            "top_suggestions": [
                "Protect tomorrow's first hour for your highest-priority task.",
                "Note the one tag that showed up most across blocks — that's your lever.",
            ],
        },
    }


def summarise(
    *,
    checkin_date: str,
    user_motivation: int | None,
    user_mood: int | None,
    motivation_reasons: list[str],
    mood_reasons: list[str],
    per_block_inputs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Returns {per_block: [{block_id, why, suggestion}], overall: {motivation, top_suggestions}}.

    `per_block_inputs` items: {block_id, title, kind, score, bucket, reasons, note}
    """
    client = _client()
    if client is None:
        return _fallback(per_block_inputs)

    schema = {
        "per_block": [
            {
                "block_id": "<id from input>",
                "why": "<one sentence, cites the user's reasons>",
                "suggestion": "<one sentence, actionable, future-facing>",
            }
        ],
        "overall": {
            "motivation": "<2-3 sentence supportive note, no platitudes>",
            "top_suggestions": ["<short actionable>", "<short actionable>", "<short actionable>"],
        },
    }
    payload = {
        "checkin_date": checkin_date,
        "user_motivation_1_5": user_motivation,
        "user_mood_1_5": user_mood,
        "motivation_reasons": motivation_reasons,
        "mood_reasons": mood_reasons,
        "blocks": per_block_inputs,
    }
    msg = (
        "Produce a JSON object with exactly this shape (preserve block_id order):\n"
        f"{json.dumps(schema, indent=2)}\n\n"
        "Rules:\n"
        "- For each block, write `why` referencing the user's `reasons` tags (or score "
        "if no tags). Keep it to ONE sentence.\n"
        "- `suggestion` must be future-facing and concrete — what to do or avoid next time.\n"
        "- `overall.motivation` should acknowledge the day honestly (don't sugarcoat low days, "
        "don't downplay good ones) and reference patterns across the blocks.\n"
        "- `overall.top_suggestions` are 2-3 highest-leverage actions for tomorrow.\n"
        "- Output JSON only.\n\n"
        f"DATA:\n{json.dumps(payload, default=str)}"
    )
    try:
        from langchain_core.messages import HumanMessage, SystemMessage

        resp = client.invoke([SystemMessage(content=_SYS_PROMPT), HumanMessage(content=msg)])
        data = json.loads(resp.content or "{}")
        # Light validation: every input block must appear in output, in order.
        out_blocks = data.get("per_block") or []
        seen_ids = {b.get("block_id") for b in out_blocks}
        for b in per_block_inputs:
            if b["block_id"] not in seen_ids:
                out_blocks.append(
                    {
                        "block_id": b["block_id"],
                        "why": "Logged.",
                        "suggestion": "Carry the lesson into tomorrow.",
                    }
                )
        return {
            "per_block": out_blocks,
            "overall": data.get("overall") or _fallback(per_block_inputs)["overall"],
        }
    except Exception as exc:  # noqa: BLE001
        log.warning("reflection_summary: LLM call failed (%s); using fallback", exc)
        return _fallback(per_block_inputs)


__all__ = ["summarise", "task_penalty"]
