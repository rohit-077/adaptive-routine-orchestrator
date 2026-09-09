"""Conversational assistant — answers FAQs and proposes plan changes.

Single LLM call per turn. The model returns JSON with one of two shapes:

  {"action": "reply", "text": "..."}                  # FAQ / clarification / push-back
  {"action": "modify_plan", "text": "...", "user_note": "..."}  # propose plan change

When `action == "modify_plan"` the caller routes `user_note` through the
existing negotiation pipeline (the same code as POST /plans/{id}/modify) and
appends the resulting alternative as a tool turn.

Uses Azure mini for sub-second latency. Falls back to gpt-4o if the mini
deployment is unconfigured.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Literal

from ..config import settings
from ._retry import llm_retry

log = logging.getLogger(__name__)


@llm_retry
def _invoke(client, messages: list[Any]) -> Any:
    return client.invoke(messages)


_SYS_PROMPT = (
    "You are ARO's planning assistant. You help users understand and adjust "
    "their daily plan.\n\n"
    "Your responsibilities:\n"
    "1. Answer questions about how ARO works, what blocks mean, why a plan "
    "looks the way it does. Be concise.\n"
    "2. When the user asks to change today's plan (e.g. 'move my workout to "
    "evening', 'I'm tired today, drop the run'), propose the change by emitting "
    "a `modify_plan` action. The Negotiator agent will validate it and either "
    "produce a new plan or push back with a reason.\n"
    "3. Push back when a request is unreasonable for the user's stated goals — "
    "e.g. 'skip sleep entirely' or 'remove all workouts this week'. Don't lecture; "
    "ask one short clarifying question.\n"
    "4. If the user asks about insights, weekly trends, or data analysis, say "
    "those will land in the Dashboards tab and offer to help with plan changes.\n\n"
    "Output format — reply with a JSON object only, no prose around it:\n"
    '  {"action": "reply", "text": "..."}\n'
    '  {"action": "modify_plan", "text": "<one-line summary of what you\'re '
    'trying to do>", "user_note": "<concise instruction for the negotiator>"}\n\n'
    "Keep `text` under 80 words. Keep `user_note` under 30 words and concrete: "
    "what to change, on which date, and why."
)


def _client():
    """Lazy-load the chat LLM. Mini if configured, else fall back to planner config."""
    from langchain_openai import AzureChatOpenAI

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
            temperature=0.3,
            max_tokens=512,
            model_kwargs={"response_format": {"type": "json_object"}},
        )
    if not (
        settings.azure_openai_api_key
        and settings.azure_openai_endpoint
        and settings.azure_openai_deployment
    ):
        return None
    return AzureChatOpenAI(
        azure_endpoint=settings.azure_openai_endpoint,
        azure_deployment=settings.azure_openai_deployment,
        api_version=settings.azure_openai_api_version,
        api_key=settings.azure_openai_api_key,
        temperature=0.3,
        max_tokens=512,
        model_kwargs={"response_format": {"type": "json_object"}},
    )


AssistantAction = Literal["reply", "modify_plan"]


def respond(
    *,
    history: list[dict[str, str]],
    user_message: str,
    plan_context: dict[str, Any] | None = None,
    user_context: dict[str, Any] | None = None,
    summary: str | None = None,
    user_name: str | None = None,
) -> dict[str, Any]:
    """Run one assistant turn.

    Args:
      history: prior turns as [{"role": "user"|"assistant", "content": "..."}].
        Pass at most ~20; older turns should be folded into `summary`.
      user_message: the new user message text.
      plan_context: optional dict with the plan the conversation is pinned to —
        e.g. {"plan_id": "...", "plan_date": "...", "blocks": [...]}.
      summary: rolling summary of older turns, when history was compacted.

    Returns:
      {"action": "reply"|"modify_plan", "text": str, "user_note": str|None}
    """
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    client = _client()
    if client is None:
        raise RuntimeError("Assistant LLM not configured (Azure keys missing).")

    sys_parts = [_SYS_PROMPT]
    if user_name:
        first = user_name.strip().split()[0] if user_name.strip() else ""
        if first:
            sys_parts.append(
                f"\nThe user's name is {first}. Address them by name naturally — "
                "e.g. open your first reply in a fresh thread with 'Hi {name},' but "
                "don't repeat the name in every message.".replace("{name}", first)
            )
    if summary:
        sys_parts.append(f"\nEarlier-conversation summary:\n{summary}")
    if user_context:
        sys_parts.append(
            "\nUser profile (use these for body-data questions — don't ask the user "
            "to repeat themselves). `derived_targets` are precomputed: cite them "
            "directly when relevant.\n"
            f"{json.dumps(user_context, default=str)[:1500]}"
        )
    if plan_context:
        sys_parts.append(
            f"\nCurrent plan context (read-only):\n{json.dumps(plan_context, default=str)[:2000]}"
        )

    messages: list[Any] = [SystemMessage(content="\n".join(sys_parts))]
    for turn in history[-20:]:
        if turn["role"] == "user":
            messages.append(HumanMessage(content=turn["content"]))
        elif turn["role"] == "assistant":
            messages.append(AIMessage(content=turn["content"]))
    messages.append(HumanMessage(content=user_message))

    resp = _invoke(client, messages)
    raw = (resp.content or "").strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        log.warning("assistant: non-JSON reply, returning as plain text: %r", raw[:200])
        return {"action": "reply", "text": raw or "Sorry — I didn't understand."}

    action = data.get("action")
    text = (data.get("text") or "").strip()
    if action == "modify_plan":
        note = (data.get("user_note") or "").strip()
        if not note:
            return {
                "action": "reply",
                "text": text or "I'd like to change the plan but need more detail.",
            }
        return {"action": "modify_plan", "text": text, "user_note": note}
    return {"action": "reply", "text": text or "(no reply)"}


__all__ = ["respond"]
