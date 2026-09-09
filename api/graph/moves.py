"""Deterministic application of Negotiator move deltas onto a Plan.

Spec: docs/architecture/agent_prompts.md §4 (move ops) + §6 (re-scoring loop
inside the negotiate node). The Negotiator emits deltas — this module turns
each delta into a concrete candidate Plan that Constraint + score_plan can
re-evaluate.

Supported ops (matching the system prompt in api/prompts/negotiator.md):
  - move:   {op, block_index, new_start?, new_end?}
  - shrink: {op, block_index, new_end?, new_duration_min?}
  - drop:   {op, block_index}
  - add:    {op, kind, start, end, title, goal_id?, reason?, intensity?, tags?}

Dates can be ISO datetimes ("2026-04-30T07:00:00") OR clock-only ("07:00") —
the latter is combined with the plan's `plan_date`. Invalid moves are dropped
with a warning; the function never raises on a single bad move.
"""

from __future__ import annotations

import logging
from copy import deepcopy
from datetime import date as date_cls
from datetime import datetime
from typing import Any
from uuid import UUID

from ..schemas import Block, Plan

log = logging.getLogger(__name__)


def _parse_dt(value: Any, plan_date: date_cls) -> datetime | None:
    """Accept full ISO datetime or HH:MM clock time; return aware-naive datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    s = str(value).strip()
    # Full ISO first.
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00").replace("+00:00", ""))
    except ValueError:
        pass
    # HH:MM[:SS] — combine with plan_date.
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            t = datetime.strptime(s, fmt).time()
            return datetime.combine(plan_date, t)
        except ValueError:
            continue
    return None


def _coerce_goal_id(value: Any) -> UUID | None:
    if value in (None, "", "null"):
        return None
    try:
        return UUID(str(value))
    except (ValueError, AttributeError):
        return None


def apply_moves(plan: Plan, moves: list[dict[str, Any]]) -> Plan:
    """Return a new Plan with `moves` applied. Original is not mutated.

    Drop ops are deferred to the end so other ops can reference original
    indices without confusion.
    """
    if not moves:
        return deepcopy(plan)

    blocks: list[Block] = [b.model_copy() for b in plan.blocks]
    drop_indices: set[int] = set()
    additions: list[Block] = []

    for m in moves:
        op = m.get("op")
        try:
            if op == "move":
                idx = int(m["block_index"])
                if idx < 0 or idx >= len(blocks):
                    raise IndexError(f"move: block_index {idx} out of range")
                b = blocks[idx]
                ns = _parse_dt(m.get("new_start"), plan.plan_date)
                ne = _parse_dt(m.get("new_end"), plan.plan_date)
                if ns is None and ne is None:
                    raise ValueError("move: needs new_start or new_end")
                if ns is not None and ne is None:
                    duration = b.end - b.start
                    ne = ns + duration
                if ne is not None and ns is None:
                    duration = b.end - b.start
                    ns = ne - duration
                blocks[idx] = b.model_copy(update={"start": ns, "end": ne})

            elif op == "shrink":
                idx = int(m["block_index"])
                if idx < 0 or idx >= len(blocks):
                    raise IndexError(f"shrink: block_index {idx} out of range")
                b = blocks[idx]
                if "new_end" in m:
                    ne = _parse_dt(m["new_end"], plan.plan_date)
                    if ne is None or ne <= b.start:
                        raise ValueError("shrink: invalid new_end")
                    blocks[idx] = b.model_copy(update={"end": ne})
                elif "new_duration_min" in m:
                    mins = int(m["new_duration_min"])
                    if mins <= 0:
                        raise ValueError("shrink: duration must be > 0")
                    new_end = b.start.replace() + (b.end - b.start) * 0  # naive
                    from datetime import timedelta

                    new_end = b.start + timedelta(minutes=mins)
                    blocks[idx] = b.model_copy(update={"end": new_end})
                else:
                    raise ValueError("shrink: needs new_end or new_duration_min")

            elif op == "drop":
                idx = int(m["block_index"])
                if idx < 0 or idx >= len(blocks):
                    raise IndexError(f"drop: block_index {idx} out of range")
                drop_indices.add(idx)

            elif op == "add":
                start = _parse_dt(m.get("start"), plan.plan_date)
                end = _parse_dt(m.get("end"), plan.plan_date)
                if start is None or end is None or end <= start:
                    raise ValueError("add: invalid start/end")
                additions.append(
                    Block(
                        start=start,
                        end=end,
                        kind=m.get("kind", "shallow"),
                        goal_id=_coerce_goal_id(m.get("goal_id")),
                        title=m.get("title", "(unnamed)"),
                        reason=m.get("reason", "added by Negotiator"),
                        tags=list(m.get("tags", [])),
                        intensity=m.get("intensity"),
                    )
                )

            else:
                raise ValueError(f"unknown op '{op}'")

        except Exception as exc:
            log.warning("dropping invalid move %s: %s", m, exc)

    # Apply drops + additions; sort by start time for stable downstream behavior.
    surviving = [b for i, b in enumerate(blocks) if i not in drop_indices]
    surviving.extend(additions)
    surviving.sort(key=lambda b: b.start)

    return plan.model_copy(update={"blocks": surviving})


__all__ = ["apply_moves"]
