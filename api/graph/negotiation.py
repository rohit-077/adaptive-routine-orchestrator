"""LangGraph negotiation state machine.

Spec: docs/architecture/agent_prompts.md §6.

Nodes: plan → validate → (commit | negotiate) → (commit | escalate | plan)

State:
  NegotiationState — turn counter, current Plan, ScoredViolation[], history,
  user_note, patterns, status.

Negotiate node owns the deterministic re-scoring loop required by §6:
  Negotiator.LLM(plan, violations) → alternatives[]
    for each alt: apply_moves → constraint.evaluate_plan → score_plan
    rank by (hard_count asc, total_penalty asc)
    pick top → set as candidate plan, route per §6 edges.

This module is the orchestration layer; the LLM-call and severity layers live
in api/agents/* and api/scoring/* respectively.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from datetime import date as date_cls
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from ..agents import constraint as constraint_agent
from ..agents import negotiator as negotiator_agent
from ..agents import planner as planner_agent
from ..schemas import NegotiationTurn, Plan, ScoredViolation
from ..scoring.score import score_plan
from ..scoring.snapshot import build_scoring_snapshot
from ..services import observability as obs
from .moves import apply_moves

log = logging.getLogger(__name__)

_MAX_TURNS = 4
NegotiationStatus = Literal["running", "resolved", "escalated"]

# §6.4 — soft timeout = log warning; hard timeout = trigger fallback.
# Tuple is (soft_seconds, hard_seconds).
_TIMEOUTS: dict[str, tuple[float, float]] = {
    "plan": (15.0, 60.0),
    "validate": (3.0, 8.0),
    "negotiate": (10.0, 30.0),
}

# Single executor shared across nodes — daemon threads, no shutdown coupling.
_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="aro-node")


class NodeHardTimeout(Exception):  # noqa: N818 — renaming ripples through every call site
    """Raised when a node exceeds its hard timeout (caller applies fallback)."""


def _run_with_timeout(name: str, fn: Callable[[], Any]) -> Any:
    """Run `fn` with §6.4 soft/hard timeout policy.

    - Soft breach: log a warning but continue waiting.
    - Hard breach: cancel logically (the thread keeps running but its result
      is discarded) and raise NodeHardTimeout — caller applies the spec's
      per-node fallback.
    """
    soft, hard = _TIMEOUTS[name]
    started = time.monotonic()
    fut = _EXECUTOR.submit(fn)
    try:
        return fut.result(timeout=soft)
    except FuturesTimeoutError:
        log.warning(
            "node=%s soft timeout (%.1fs) exceeded — waiting up to hard %.1fs", name, soft, hard
        )
    try:
        return fut.result(timeout=max(0.0, hard - (time.monotonic() - started)))
    except FuturesTimeoutError as exc:
        log.error("node=%s HARD timeout (%.1fs) — applying fallback", name, hard)
        raise NodeHardTimeout(name) from exc


class NegotiationState(TypedDict, total=False):
    """LangGraph state — see agent_prompts.md §6."""

    # Plan-creation inputs (consumed by the plan node)
    plan_inputs: dict[str, Any]
    # Live state
    plan: Plan
    violations: list[ScoredViolation]
    turn: int  # 0 on entry; incremented by negotiate
    history: list[NegotiationTurn]
    user_note: str | None
    patterns: list[dict[str, Any]]
    status: NegotiationStatus
    # Set by commit_node when scoring snapshot inputs are available
    # (data_model.md §1.17 / scoring_system.md §10).
    scoring_snapshot: dict[str, Any] | None
    # Internal book-keeping
    prior_soft_count: int
    final_route: Literal["commit", "escalate", "plan", ""]
    # §6.4 — node names that hit hard timeout this run (e.g. ["plan","negotiate"]).
    # Surfaces to the Debates tab and to LangFuse so degraded runs are auditable.
    timeout_flags: list[str]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _hard_count(violations: list[ScoredViolation]) -> int:
    return sum(1 for v in violations if v.source == "rule_hard")


def _soft_count(violations: list[ScoredViolation]) -> int:
    return sum(1 for v in violations if v.source == "rule_soft")


def _score_total_penalty(
    plan: Plan,
    state: Any,
    difficulty: dict[str, str] | None,
    dynamic_state: dict[str, float] | None,
) -> float:
    res = score_plan(plan, state, difficulty=difficulty, dynamic_state=dynamic_state)
    return -float(res.penalty_total)  # penalty_total is negative; flip sign


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

_PLANNER_KEYS = {
    "user_profile",
    "goals",
    "constraints",
    "plan_date",
    "calendar_events",
    "patterns",
    "prior_plan",
    "strategy_hint",
    "domain_hints",
    "rules",
}


def plan_node(state: NegotiationState) -> dict[str, Any]:
    """Run Planner. Used for the seed plan AND for re-seed after a negotiate
    that promoted an alternative requiring a fresh fill (§6: 'negotiate → plan
    if turn < 4 AND status == RESOLVED').

    §6.4 fallback on hard timeout: use prior plan (yesterday's, or the current
    in-flight plan during re-seed) and flag. If no prior plan exists we have
    nothing to commit, so we let the timeout propagate as a hard failure.
    """
    raw_inputs = state.get("plan_inputs") or {}
    inputs = {k: v for k, v in raw_inputs.items() if k in _PLANNER_KEYS}

    cur = state.get("plan")
    if cur is not None and state.get("turn", 0) > 0:
        inputs.setdefault("prior_plan", cur.model_dump(mode="json"))

    history = list(state.get("history") or [])
    flags = list(state.get("timeout_flags") or [])
    turn_idx = int(state.get("turn", 0))

    with obs.span(
        "plan_node", metadata={"turn": turn_idx, "reseed": cur is not None and turn_idx > 0}
    ) as sp:
        try:
            plan, _extras = _run_with_timeout(
                "plan",
                lambda: planner_agent.propose_plan(**inputs),
            )
        except NodeHardTimeout:
            prior = cur or inputs.get("prior_plan")
            if prior is None:
                sp.update(level="ERROR", metadata={"timeout": "hard", "fallback": "none"})
                raise
            if not isinstance(prior, Plan):
                prior = Plan.model_validate(prior)
            flags.append("plan")
            sp.update(
                level="WARNING",
                metadata={"timeout": "hard", "fallback": "prior_plan"},
                output={"plan_id": str(prior.id)},
            )
            history.append(
                NegotiationTurn(
                    iteration=turn_idx,
                    agent="planner",
                    output={"timeout": "hard", "fallback": "prior_plan", "plan_id": str(prior.id)},
                )
            )
            return {"plan": prior, "history": history, "status": "running", "timeout_flags": flags}

        sp.update(output={"plan_id": str(plan.id), "blocks": len(plan.blocks)})

    history.append(
        NegotiationTurn(
            iteration=turn_idx,
            agent="planner",
            output={"plan_id": str(plan.id), "blocks": len(plan.blocks)},
        )
    )
    return {"plan": plan, "history": history, "status": "running", "timeout_flags": flags}


def validate_node(state: NegotiationState) -> dict[str, Any]:
    """Run Constraint Agent on the current plan."""
    inputs = state.get("plan_inputs") or {}
    plan = state["plan"]
    severity_state = inputs.get("severity_state")
    difficulty = inputs.get("difficulty") or {}
    dynamic_state = inputs.get("dynamic_state") or {}
    enrich = bool(inputs.get("enrich_violations", False))  # off by default — saves Groq calls

    history = list(state.get("history") or [])
    flags = list(state.get("timeout_flags") or [])
    turn_idx = int(state.get("turn", 0))

    with obs.span("validate_node", metadata={"turn": turn_idx, "enrich": enrich}) as sp:
        try:
            violations = _run_with_timeout(
                "validate",
                lambda: constraint_agent.evaluate_plan(
                    plan,
                    severity_state,
                    difficulty=difficulty,
                    dynamic_state=dynamic_state,
                    enrich=enrich,
                ),
            )
        except NodeHardTimeout:
            flags.append("validate")
            sp.update(level="WARNING", metadata={"timeout": "hard", "fallback": "empty_violations"})
            history.append(
                NegotiationTurn(
                    iteration=turn_idx,
                    agent="constraint",
                    output={"timeout": "hard", "fallback": "empty_violations"},
                )
            )
            return {
                "violations": [],
                "history": history,
                "prior_soft_count": 0,
                "timeout_flags": flags,
            }

        h, s = _hard_count(violations), _soft_count(violations)
        sp.update(output={"hard": h, "soft": s, "total": len(violations)})

    history.append(
        NegotiationTurn(
            iteration=turn_idx,
            agent="constraint",
            output={"hard": h, "soft": s, "total": len(violations)},
        )
    )
    return {
        "violations": violations,
        "history": history,
        "prior_soft_count": s,
        "timeout_flags": flags,
    }


def negotiate_node(state: NegotiationState) -> dict[str, Any]:
    """Negotiator → re-score loop. Picks best candidate, sets routing flag."""
    turn = int(state.get("turn", 0)) + 1
    plan = state["plan"]
    violations = list(state.get("violations") or [])
    inputs = state.get("plan_inputs") or {}
    severity_state = inputs.get("severity_state")
    difficulty = inputs.get("difficulty") or {}
    dynamic_state = inputs.get("dynamic_state") or {}
    prior_soft = int(state.get("prior_soft_count", _soft_count(violations)))

    history = list(state.get("history") or [])
    flags = list(state.get("timeout_flags") or [])

    nego_span_cm = obs.span(
        "negotiate_node",
        metadata={
            "turn": turn,
            "input_hard": _hard_count(violations),
            "input_soft": _soft_count(violations),
        },
    )
    nego_span = nego_span_cm.__enter__()
    try:
        try:
            nt = _run_with_timeout(
                "negotiate",
                lambda: negotiator_agent.negotiate(
                    plan,
                    violations,
                    patterns=state.get("patterns") or [],
                    user_note=state.get("user_note"),
                    turn_number=turn,
                ),
            )
        except NodeHardTimeout:
            flags.append("negotiate")
            nego_span.update(level="WARNING", metadata={"timeout": "hard", "fallback": "skip_turn"})
            history.append(
                NegotiationTurn(
                    iteration=turn,
                    agent="negotiator",
                    output={"timeout": "hard", "fallback": "skip_turn"},
                )
            )
            nego_span_cm.__exit__(None, None, None)
            if turn >= _MAX_TURNS:
                return {
                    "turn": turn,
                    "history": history,
                    "status": "escalated",
                    "final_route": "escalate",
                    "timeout_flags": flags,
                }
            return {
                "turn": turn,
                "history": history,
                "status": "running",
                "final_route": "plan",
                "timeout_flags": flags,
            }
    except BaseException:
        nego_span_cm.__exit__(None, None, None)
        raise
    alternatives = (nt.output or {}).get("alternatives") or []
    nego_status = (nt.output or {}).get("status") or "resolved"

    # Apply each alternative deterministically; re-validate; rank.
    ranked: list[dict[str, Any]] = []
    for ai, alt in enumerate(alternatives):
        moves = alt.get("moves") or []
        try:
            cand = apply_moves(plan, moves)
        except Exception as exc:
            log.warning("apply_moves failed for alt %d: %s", ai, exc)
            continue
        try:
            cand_violations = constraint_agent.evaluate_plan(
                cand,
                severity_state,
                difficulty=difficulty,
                dynamic_state=dynamic_state,
                enrich=False,
            )
        except Exception as exc:
            log.warning("re-validate failed for alt %d: %s", ai, exc)
            continue
        try:
            penalty = _score_total_penalty(cand, severity_state, difficulty, dynamic_state)
        except Exception as exc:
            log.warning("re-score failed for alt %d: %s", ai, exc)
            penalty = float("inf")

        ranked.append(
            {
                "alt_index": ai,
                "candidate": cand,
                "violations": cand_violations,
                "hard": _hard_count(cand_violations),
                "soft": _soft_count(cand_violations),
                "penalty": penalty,
                "raw": alt,
            }
        )

    # Rank: 0-hard first; then lowest soft; then lowest penalty.
    ranked.sort(key=lambda r: (r["hard"], r["soft"], r["penalty"]))
    history.append(
        NegotiationTurn(
            iteration=turn,
            agent="negotiator",
            output={
                "alternatives_count": len(alternatives),
                "ranked": [
                    {
                        "alt_index": r["alt_index"],
                        "hard": r["hard"],
                        "soft": r["soft"],
                        "penalty": round(r["penalty"], 2),
                    }
                    for r in ranked
                ],
                "llm_status": nego_status,
                "notes": (nt.output or {}).get("notes"),
            },
        )
    )

    # Decide route per §6 edges.
    base: dict[str, Any] = {
        "turn": turn,
        "history": history,
        "timeout_flags": flags,
    }

    def _close(route: str, top: dict[str, Any] | None) -> None:
        nego_span.update(
            output={
                "route": route,
                "alternatives_count": len(alternatives),
                "llm_status": nego_status,
                "chosen_alt": (top or {}).get("alt_index"),
                "chosen_hard": (top or {}).get("hard"),
                "chosen_soft": (top or {}).get("soft"),
            }
        )
        nego_span_cm.__exit__(None, None, None)

    if nego_status == "escalate" or not ranked:
        if turn >= _MAX_TURNS or nego_status == "escalate":
            _close("escalate", None)
            return {**base, "status": "escalated", "final_route": "escalate"}
        _close("plan", None)
        return {**base, "status": "running", "final_route": "plan"}

    top = ranked[0]
    cand_plan: Plan = top["candidate"]
    cand_violations: list[ScoredViolation] = top["violations"]

    if top["hard"] == 0 and turn < _MAX_TURNS and top["soft"] <= prior_soft:
        _close("commit", top)
        return {
            **base,
            "plan": cand_plan,
            "violations": cand_violations,
            "status": "resolved",
            "final_route": "commit",
        }

    if turn >= _MAX_TURNS and top["hard"] > 0:
        _close("escalate", top)
        return {
            **base,
            "plan": cand_plan,
            "violations": cand_violations,
            "status": "escalated",
            "final_route": "escalate",
        }

    _close("plan", top)
    return {
        **base,
        "plan": cand_plan,
        "violations": cand_violations,
        "status": "resolved",
        "final_route": "plan",
    }


def commit_node(state: NegotiationState) -> dict[str, Any]:
    """Mark the plan accepted; produce `plans.scoring` snapshot.

    Persistence is the caller's responsibility — this node returns the
    snapshot in `state["scoring_snapshot"]` for the caller to write to
    `plans.scoring` (data_model.md §1.17). Snapshots freeze difficulty
    and overrides so mid-week changes can't retroactively rescore
    (scoring_system.md §10).
    """
    plan: Plan = state["plan"]
    accepted = plan.model_copy(
        update={
            "status": "accepted",
            "iterations": int(state.get("turn", 0)),
        }
    )
    history = list(state.get("history") or [])

    inputs = state.get("plan_inputs") or {}
    snapshot: dict[str, Any] | None = None
    snap_inputs_present = (
        "difficulty_snapshot" in inputs
        and "overrides_snapshot" in inputs
        and "dynamic_state_id" in inputs
        and "rules_catalogue_version" in inputs
    )
    if snap_inputs_present:
        try:
            snapshot = build_scoring_snapshot(
                plan=accepted,
                state=inputs.get("severity_state"),
                difficulty_snapshot=inputs["difficulty_snapshot"],
                overrides_snapshot=inputs["overrides_snapshot"],
                dynamic_state=inputs.get("dynamic_state") or {},
                dynamic_state_id=inputs["dynamic_state_id"],
                rules_catalogue_version=inputs["rules_catalogue_version"],
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("commit_node: scoring snapshot failed: %s", exc)

    history.append(
        NegotiationTurn(
            iteration=int(state.get("turn", 0)),
            agent="planner",  # commit is a system action; reuse planner slot
            output={
                "committed_plan_id": str(accepted.id),
                "hard": _hard_count(state.get("violations") or []),
                "soft": _soft_count(state.get("violations") or []),
                "adherence_pct": (snapshot or {}).get("adherence_pct"),
                "plan_version": (snapshot or {}).get("plan_version"),
            },
        )
    )
    return {
        "plan": accepted,
        "status": "resolved",
        "history": history,
        "final_route": "commit",
        "scoring_snapshot": snapshot,
    }


def escalate_node(state: NegotiationState) -> dict[str, Any]:
    """Mark plan escalated; surface to caller. No auto-commit."""
    plan: Plan = state["plan"]
    escalated = plan.model_copy(
        update={
            "status": "escalated",
            "iterations": int(state.get("turn", 0)),
        }
    )
    return {"plan": escalated, "status": "escalated", "final_route": "escalate"}


# ---------------------------------------------------------------------------
# Edges
# ---------------------------------------------------------------------------


def _from_validate(state: NegotiationState) -> str:
    if _hard_count(state.get("violations") or []) == 0:
        return "commit"
    return "negotiate"


def _from_negotiate(state: NegotiationState) -> str:
    route = state.get("final_route") or ""
    if route == "commit":
        return "commit"
    if route == "escalate":
        return "escalate"
    if route == "plan":
        return "plan"
    # Defensive fallback — shouldn't happen.
    return "escalate"


# ---------------------------------------------------------------------------
# Graph build + public entry
# ---------------------------------------------------------------------------


def _build_graph():
    g: StateGraph = StateGraph(NegotiationState)
    g.add_node("plan", plan_node)
    g.add_node("validate", validate_node)
    g.add_node("negotiate", negotiate_node)
    g.add_node("commit", commit_node)
    g.add_node("escalate", escalate_node)

    g.add_edge(START, "plan")
    g.add_edge("plan", "validate")
    g.add_conditional_edges(
        "validate", _from_validate, {"commit": "commit", "negotiate": "negotiate"}
    )
    g.add_conditional_edges(
        "negotiate", _from_negotiate, {"commit": "commit", "escalate": "escalate", "plan": "plan"}
    )
    g.add_edge("commit", END)
    g.add_edge("escalate", END)
    return g.compile()


_GRAPH = None


def get_graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = _build_graph()
    return _GRAPH


def run_negotiation(
    *,
    user_profile: dict[str, Any],
    goals: list[dict[str, Any]],
    constraints: list[dict[str, Any]],
    plan_date: date_cls,
    severity_state: Any = None,
    difficulty: dict[str, str] | None = None,
    dynamic_state: dict[str, float] | None = None,
    calendar_events: list[dict[str, Any]] | None = None,
    patterns: list[dict[str, Any]] | None = None,
    rules: dict[str, Any] | None = None,
    user_note: str | None = None,
    enrich_violations: bool = False,
    difficulty_snapshot: dict[str, str] | None = None,
    overrides_snapshot: list[str] | None = None,
    dynamic_state_id: Any | None = None,
    rules_catalogue_version: str | None = None,
    recursion_limit: int = 25,
) -> NegotiationState:
    """One full plan-commit cycle through the state machine.

    Returns the terminal state. `state["plan"].status` is "accepted" on commit
    and "escalated" on escalate. `state["history"]` lists every NegotiationTurn
    in order — this is the audit trail used by the Debates tab.
    """
    plan_inputs = {
        "user_profile": user_profile,
        "goals": goals,
        "constraints": constraints,
        "plan_date": plan_date,
        "calendar_events": calendar_events or [],
        "patterns": patterns or [],
        "rules": rules or {},
        # Carried for validate / negotiate nodes:
        "severity_state": severity_state,
        "difficulty": difficulty or {},
        "dynamic_state": dynamic_state or {},
        "enrich_violations": enrich_violations,
    }
    # Frozen snapshot inputs for plans.scoring (data_model.md §1.17).
    # Only attached when caller provides all four — commit_node skips
    # snapshot computation otherwise.
    if (
        difficulty_snapshot is not None
        and overrides_snapshot is not None
        and dynamic_state_id is not None
        and rules_catalogue_version is not None
    ):
        plan_inputs["difficulty_snapshot"] = difficulty_snapshot
        plan_inputs["overrides_snapshot"] = overrides_snapshot
        plan_inputs["dynamic_state_id"] = dynamic_state_id
        plan_inputs["rules_catalogue_version"] = rules_catalogue_version

    initial: NegotiationState = {
        "plan_inputs": plan_inputs,
        "turn": 0,
        "history": [],
        "user_note": user_note,
        "patterns": patterns or [],
        "status": "running",
        "scoring_snapshot": None,
        "prior_soft_count": 0,
        "final_route": "",
        "timeout_flags": [],
    }
    graph = get_graph()
    result: NegotiationState = graph.invoke(initial, config={"recursion_limit": recursion_limit})
    return result


__all__ = ["NegotiationState", "run_negotiation", "get_graph"]
