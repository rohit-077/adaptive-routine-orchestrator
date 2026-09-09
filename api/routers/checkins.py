"""POST /api/v1/checkins — end-of-day reflection.

Spec: api_contract.md §6.

Always returns one insight — either pattern-derived (from `insights` table,
most recent active row whose `evidence_kind` plausibly relates to today's
checkin) or a streak-stat fallback. Per spec: "Never null."
"""

from __future__ import annotations

import contextlib
import logging
from datetime import date as date_cls
from datetime import timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(tags=["checkins"])


class _AnswerIn(BaseModel):
    q: str
    block_id: str | None = None
    a: str | None = None


class CheckinIn(BaseModel):
    date: date_cls = Field(alias="date")
    energy: int | None = Field(default=None, ge=1, le=4)
    mood: int | None = Field(default=None, ge=1, le=5)
    soreness: int | None = Field(default=None, ge=0, le=4)
    stress: int | None = Field(default=None, ge=0, le=4)
    answers: list[_AnswerIn] = Field(default_factory=list)
    freetext: str | None = None

    model_config = {"populate_by_name": True}


def _select_insight(s, user_id: UUID) -> dict[str, Any]:
    """Return one insight: most-recent active row, else streak-stat fallback."""
    row = s.execute(
        select(models.Insight)
        .where(
            models.Insight.user_id == user_id,
            models.Insight.active.is_(True),
        )
        .order_by(desc(models.Insight.created_at))
        .limit(1)
    ).scalar_one_or_none()
    if row is not None:
        return {
            "id": str(row.id),
            "text": row.body,
            "suggestion": row.suggestion,
            "domain": row.domain,
            "confidence": float(row.confidence),
        }
    # Fallback: surface a real streak stat so the user sees signal, not filler.
    today = date_cls.today()
    week_ago = today - timedelta(days=7)
    checkins_7d = (
        s.execute(
            select(func.count(models.CheckIn.id)).where(
                models.CheckIn.user_id == user_id,
                models.CheckIn.checkin_date > week_ago,
                models.CheckIn.checkin_date <= today,
            )
        ).scalar_one()
        or 0
    )
    if checkins_7d >= 5:
        text = f"You've reflected {checkins_7d} of the last 7 days — that's a real habit forming."
    elif checkins_7d >= 2:
        text = (
            f"{checkins_7d} reflections this week. A few more days of data "
            "and patterns will start emerging."
        )
    else:
        text = "First checkins logged. Patterns need ~5 days of data — keep going."
    return {
        "id": "fallback_streak",
        "text": text,
        "suggestion": None,
        "domain": None,
        "confidence": 0.0,
    }


@router.get("/checkins/today")
def get_today_checkin(
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any] | None:
    """Return the user's most recent checkin for today, or None."""
    import json as _json

    today = date_cls.today()
    row = s.execute(
        select(models.CheckIn).where(
            models.CheckIn.user_id == user_id,
            models.CheckIn.checkin_date == today,
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    note: dict[str, Any] = {}
    if row.note:
        try:
            note = _json.loads(row.note)
        except Exception:  # noqa: BLE001
            note = {}
    return {
        "checkin_id": str(row.id),
        "date": row.checkin_date.isoformat(),
        "energy": row.energy,
        "mood": row.mood,
        "answers": note.get("answers", []),
        "freetext": note.get("freetext"),
    }


def _build_summary(s: Session, user_id: UUID, payload: CheckinIn) -> dict[str, Any] | None:
    """Compose the per-task + overall debrief for the just-submitted checkin."""
    from ..services.reflection_summary import summarise, task_penalty

    # Find the plan whose blocks were reflected on. Prefer accepted plan for
    # the checkin date; fall back to the most recent prior plan with blocks.
    plan = s.execute(
        select(models.Plan).where(
            models.Plan.user_id == user_id,
            models.Plan.plan_date == payload.date,
            models.Plan.status == "accepted",
        )
    ).scalar_one_or_none()
    if plan is None:
        plan = s.execute(
            select(models.Plan)
            .where(
                models.Plan.user_id == user_id,
                models.Plan.plan_date <= payload.date,
                models.Plan.status.in_(("accepted", "superseded")),
            )
            .order_by(desc(models.Plan.plan_date))
            .limit(1)
        ).scalar_one_or_none()
    if plan is None:
        return None

    blocks_by_key: dict[str, dict[str, Any]] = {}
    for i, b in enumerate(plan.blocks or []):
        if not isinstance(b, dict):
            continue
        key = b.get("block_id") or f"idx-{i}"
        blocks_by_key[key] = b

    # Group answers by block.
    per_block: dict[str, dict[str, Any]] = {}
    motivation = None
    mood_val = payload.mood
    motivation_reasons: list[str] = []
    mood_reasons: list[str] = []
    for a in payload.answers:
        if a.q == "motivation":
            with contextlib.suppress(ValueError):
                motivation = int(a.a) if a.a else None
            continue
        if a.q == "motivation_reason":
            motivation_reasons = [x for x in (a.a or "").split(",") if x]
            continue
        if a.q == "mood_reason":
            mood_reasons = [x for x in (a.a or "").split(",") if x]
            continue
        k = a.block_id
        if not k:
            continue
        slot = per_block.setdefault(k, {"reasons": [], "note": "", "score": None})
        if a.q == "task_score":
            with contextlib.suppress(ValueError):
                slot["score"] = int(a.a) if a.a is not None else None
        elif a.q.startswith("task_reason_"):
            slot["reasons"] = [x for x in (a.a or "").split(",") if x]
        elif a.q == "task_note":
            slot["note"] = a.a or ""

    per_block_inputs: list[dict[str, Any]] = []
    for k, v in per_block.items():
        if v.get("score") is None:
            continue
        b = blocks_by_key.get(k, {})
        score = int(v["score"])
        per_block_inputs.append(
            {
                "block_id": k,
                "title": b.get("title") or (b.get("kind") or "task").replace("_", " "),
                "kind": b.get("kind"),
                "score": score,
                "penalty": task_penalty(score),
                "reasons": v["reasons"],
                "note": v["note"],
            }
        )
    if not per_block_inputs:
        return None

    narrative = summarise(
        checkin_date=payload.date.isoformat(),
        user_motivation=motivation,
        user_mood=mood_val,
        motivation_reasons=motivation_reasons,
        mood_reasons=mood_reasons,
        per_block_inputs=per_block_inputs,
    )
    # Merge LLM narrative back with deterministic penalty + meta.
    narrative_by_id = {b["block_id"]: b for b in (narrative.get("per_block") or [])}
    blocks_out: list[dict[str, Any]] = []
    total_penalty = 0.0
    for b in per_block_inputs:
        n = narrative_by_id.get(b["block_id"], {})
        blocks_out.append(
            {
                "block_id": b["block_id"],
                "title": b["title"],
                "kind": b["kind"],
                "score": b["score"],
                "penalty": b["penalty"],
                "reasons": b["reasons"],
                "note": b["note"],
                "why": n.get("why") or "Logged.",
                "suggestion": n.get("suggestion") or "Carry the lesson into tomorrow.",
            }
        )
        total_penalty += b["penalty"]
    return {
        "plan_id": str(plan.id),
        "plan_date": plan.plan_date.isoformat(),
        "total_penalty": round(total_penalty, 2),
        "max_penalty": round(len(per_block_inputs) * 10.0, 2),
        "per_block": blocks_out,
        "overall": narrative.get("overall") or {},
    }


@router.post("/checkins", status_code=status.HTTP_201_CREATED)
def post_checkin(
    payload: CheckinIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> dict[str, Any]:
    if s.get(models.User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")

    # answers + freetext aren't first-class columns on `checkins` — fold them
    # into `note` as a structured JSON string so we don't lose them. The
    # numeric self-ratings are what Mode B / Mode C consume directly.
    note_blob: dict[str, Any] = {}
    if payload.answers:
        note_blob["answers"] = [a.model_dump(exclude_none=True) for a in payload.answers]
    if payload.freetext:
        note_blob["freetext"] = payload.freetext
    note = None
    if note_blob:
        import json as _json

        note = _json.dumps(note_blob, separators=(",", ":"))

    stmt = (
        pg_insert(models.CheckIn)
        .values(
            user_id=user_id,
            checkin_date=payload.date,
            energy=payload.energy,
            mood=payload.mood,
            soreness=payload.soreness,
            stress=payload.stress,
            note=note,
        )
        .on_conflict_do_update(
            index_elements=["user_id", "checkin_date"],
            set_={
                "energy": payload.energy,
                "mood": payload.mood,
                "soreness": payload.soreness,
                "stress": payload.stress,
                "note": note,
            },
        )
        .returning(models.CheckIn.id)
    )
    result = s.execute(stmt)
    checkin_id = result.scalar_one()
    s.commit()

    insight = _select_insight(s, user_id)
    try:
        summary = _build_summary(s, user_id, payload)
    except Exception as exc:  # noqa: BLE001
        log.warning("checkin: summary build failed for user=%s: %s", user_id, exc)
        summary = None
    log.info("checkin: user=%s date=%s id=%s", user_id, payload.date, checkin_id)
    return {"checkin_id": str(checkin_id), "insight": insight, "summary": summary}


__all__ = ["router"]
