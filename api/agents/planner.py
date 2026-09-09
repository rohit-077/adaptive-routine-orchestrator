"""Planner Agent — propose a daily/weekly Plan.

Spec: docs/architecture/agent_prompts.md §1, aro_pipeline.md §276.
Model: GPT-4o (the only paid agent; ~$2-4/mo per agent_prompts.md §1).
Output: Plan (data_model.md §4) plus `unplaced` and `soft_violations` side
channels exposed via the returned dict on the `extras` attribute.

The Planner is the only entry point for plan creation. The Negotiator emits
deltas (moves) over an existing plan; the Planner produces the seed.
"""

from __future__ import annotations

import json
import logging
from datetime import date as date_cls
from typing import Any
from uuid import uuid4

from ..config import settings
from ..schemas import Block, Plan
from ._retry import llm_retry

log = logging.getLogger(__name__)

_PROMPT_PATH = "api/prompts/planner.md"

_SYS_PROMPT = (
    "You are the Planner Agent for ARO, an adaptive routine orchestrator. "
    "Produce a daily plan that respects constraints and goal priorities. "
    "Reply with a JSON object matching the schema described in the user "
    "message.\n\n"
    "CRITICAL SCHEDULING RULES:\n"
    "• If user_profile.work_hours is present and plan_date is one of "
    "work_hours.days (ISO weekday: Mon=0..Sun=6), DO NOT schedule personal "
    "blocks (exercise, deep_work, meal_prep, naps, mindfulness, social, etc.) "
    "inside [work_hours.start, work_hours.end] (the user has included travel "
    "time in this window). "
    "Place them strictly before or after that window. Inside the window you may "
    "schedule meeting / shallow / admin / a single meal block only.\n"
    "• Honor calendar_events as fixed; never overlap them.\n"
    "• Never schedule anything during the user's sleep window.\n"
    "• DOMAIN GATING: only schedule blocks whose kind matches a domain the "
    "user selected (user_profile.domains). Mapping:\n"
    "    diet      → meal, meal_prep\n"
    "    fitness   → exercise\n"
    "    learning  → study, deep_work\n"
    "    sleep     → sleep, wind_down\n"
    "    career    → career, deep_work, networking, meeting\n"
    "    mental    → meditation, mindfulness, reflection, mental_offload\n"
    "  If the user did NOT pick `diet`, DO NOT add meal or meal_prep blocks. "
    "If they did NOT pick `fitness`, DO NOT add exercise blocks. Same for the "
    "others. shallow / admin / work / meeting are always allowed because they "
    "represent the user's existing commitments, not aspirational blocks."
)


def _llm_client():
    """Lazy-load the Planner LLM. Returns None if the selected backend is
    unconfigured. Backend chosen by settings.planner_provider:
      - "azure"  -> AzureChatOpenAI (canonical, per agent_prompts.md §1)
      - "github" -> ChatOpenAI against GitHub Models (free dev fallback)
      - "openai" -> ChatOpenAI against api.openai.com
    Temperature 0.3 per agent_prompts.md §0 rule 5.
    """
    provider = (settings.planner_provider or "azure").lower()
    common_kwargs: dict[str, Any] = {
        "temperature": 0.3,
        "max_tokens": 4096,
        "model_kwargs": {"response_format": {"type": "json_object"}},
    }

    if provider == "azure":
        if not (
            settings.azure_openai_api_key
            and settings.azure_openai_endpoint
            and settings.azure_openai_deployment
        ):
            log.warning("Azure Planner unconfigured (key/endpoint/deployment)")
            return None
        try:
            from langchain_openai import AzureChatOpenAI
        except ImportError:
            log.warning("langchain-openai not installed; planner disabled")
            return None
        return AzureChatOpenAI(
            azure_endpoint=settings.azure_openai_endpoint,
            azure_deployment=settings.azure_openai_deployment,
            api_version=settings.azure_openai_api_version,
            api_key=settings.azure_openai_api_key,
            **common_kwargs,
        )

    # OpenAI-compatible path (direct OpenAI or GitHub Models).
    if not settings.openai_api_key:
        return None
    try:
        from langchain_openai import ChatOpenAI
    except ImportError:
        log.warning("langchain-openai not installed; planner disabled")
        return None
    kwargs: dict[str, Any] = {
        "model": settings.openai_planner_model,
        "api_key": settings.openai_api_key,
        **common_kwargs,
    }
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    return ChatOpenAI(**kwargs)


@llm_retry
def _invoke_json(client, user_msg: str) -> Any:
    from langchain_core.messages import HumanMessage, SystemMessage

    from ..services import observability as obs

    provider = (settings.planner_provider or "azure").lower()
    model = (
        settings.azure_openai_deployment if provider == "azure" else settings.openai_planner_model
    )
    with obs.generation(
        "planner.invoke",
        model=str(model),
        input={"system": _SYS_PROMPT[:200], "user_chars": len(user_msg)},
        metadata={"provider": provider, "agent": "planner"},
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
        return json.loads(resp.content)


def propose_plan(
    *,
    user_profile: dict[str, Any],
    goals: list[dict[str, Any]],
    constraints: list[dict[str, Any]],
    plan_date: date_cls,
    calendar_events: list[dict[str, Any]] | None = None,
    patterns: list[dict[str, Any]] | None = None,
    prior_plan: dict[str, Any] | None = None,
    strategy_hint: str | None = None,
    domain_hints: dict[str, Any] | None = None,
    rules: dict[str, Any] | None = None,
) -> tuple[Plan, dict[str, Any]]:
    """Run the Planner. Returns (Plan, extras) where extras carries
    `unplaced` and `soft_violations` from the LLM response.

    extras = {"unplaced": [...], "soft_violations": [...], "raw": {...}}
    """
    client = _llm_client()
    if client is None:
        raise RuntimeError(
            f"Planner backend '{settings.planner_provider}' is not configured. "
            "For Azure: set AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT, "
            "AZURE_OPENAI_DEPLOYMENT. For github/openai: set OPENAI_API_KEY."
        )

    payload = {
        "user_profile": user_profile,
        "goals": goals,
        "constraints": constraints,
        "calendar_events": calendar_events or [],
        "patterns": patterns or [],
        "prior_plan": prior_plan,
        "strategy_hint": strategy_hint,
        "domain_hints": domain_hints or {},
        "rules": rules or {},
        "plan_date": plan_date.isoformat(),
    }
    schema_example = {
        "blocks": [
            {
                "kind": "deep_work",
                "start": "2026-04-30T09:00:00",
                "end": "2026-04-30T10:30:00",
                "goal_id": None,
                "title": "Top task",
                "reason": "Pattern p7: morning sessions complete more often.",
                "tags": [],
                "intensity": None,
            }
        ],
        "unplaced": [{"kind": "exercise", "reason": "no slot left"}],
        "soft_violations": [{"rule_id": "sleep_winddown_block", "block_index": 0, "severity": 0.4}],
    }
    msg = (
        "Please produce a plan for the requested date. Reply with a JSON "
        "object containing three fields: blocks, unplaced, soft_violations.\n"
        "Hard limits: at most 8 blocks total. unplaced: at most 4 items. "
        "soft_violations: at most 3 items. `reason` must be ≤ 12 words. "
        "Do not repeat blocks. Output JSON only, nothing else.\n\n"
        "Each block uses the keys: kind, start, end, goal_id, title, reason, "
        "tags, intensity. Use ISO-8601 datetime strings for start/end. Set "
        "goal_id to null if there is no matching goal UUID; do not invent "
        "UUIDs. Keep `reason` to one short sentence that cites a goal id, "
        "pattern id, or rule id.\n\n"
        "Allowed values for `kind` (use these exactly): deep_work, shallow, "
        "exercise, meal, meal_prep, grocery, sleep, wind_down, nap, meeting, "
        "admin, networking, review, rest, mental_offload, mindfulness, "
        "social, reflection. (Use `meeting` for calendar events, "
        "`deep_work` or `shallow` for learning sessions.)\n"
        "Allowed values for `intensity` (or null): low, medium, high.\n\n"
        f"OUTPUT EXAMPLE:\n{json.dumps(schema_example)}\n\n"
        f"DATA:\n{json.dumps(payload, default=str)}"
    )
    try:
        data = _invoke_json(client, msg)
    except Exception as exc:
        log.error("planner LLM call failed: %s", exc)
        raise

    raw_blocks = data.get("blocks", []) if isinstance(data, dict) else []
    blocks: list[Block] = []
    for rb in raw_blocks:
        try:
            blocks.append(Block.model_validate(rb))
        except Exception as exc:
            log.warning("dropping invalid block from planner: %s | %s", rb, exc)

    plan = Plan(
        id=uuid4(),
        plan_date=plan_date,
        status="draft",
        blocks=blocks,
        decisions=[],
        iterations=0,
    )
    extras = {
        "unplaced": data.get("unplaced", []) if isinstance(data, dict) else [],
        "soft_violations": (data.get("soft_violations", []) if isinstance(data, dict) else []),
        "raw": data,
    }
    return plan, extras


__all__ = ["propose_plan"]
