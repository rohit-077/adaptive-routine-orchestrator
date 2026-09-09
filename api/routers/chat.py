"""Conversational assistant — /api/v1/conversations.

Endpoints:
  POST   /conversations                       — start a new conversation
  GET    /conversations                       — list user's conversations (recent first)
  GET    /conversations/{id}                  — fetch with turns
  POST   /conversations/{id}/messages         — append user message; run assistant
  DELETE /conversations/{id}                  — soft delete

The assistant may emit a `modify_plan` tool call. When it does, the router
runs the same negotiation pipeline as POST /plans/{id}/modify and persists
the resulting preview as a `tool` turn, with the proposed plan id surfaced
to the client so the user can accept it via the existing /plans/{id}/accept.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents import assistant
from ..db import models
from ..rate_limit import limiter
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/conversations", tags=["chat"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class ConversationCreateIn(BaseModel):
    plan_id: UUID | None = None
    title: str | None = None


class TurnOut(BaseModel):
    id: str
    role: str
    content: str
    tool_call: dict[str, Any] | None = None
    tool_result: dict[str, Any] | None = None
    created_at: str


class ConversationOut(BaseModel):
    id: str
    user_id: str
    plan_id: str | None
    title: str | None
    summary: str | None
    created_at: str
    updated_at: str
    turns: list[TurnOut] = Field(default_factory=list)


class ConversationSummary(BaseModel):
    id: str
    title: str | None
    plan_id: str | None
    updated_at: str
    last_message_preview: str | None


class ConversationListOut(BaseModel):
    items: list[ConversationSummary]


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class MessageOut(BaseModel):
    user_turn: TurnOut
    assistant_turn: TurnOut
    tool_turn: TurnOut | None = None
    proposed_plan_id: str | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _serialize_turn(t: models.ConversationTurn) -> TurnOut:
    return TurnOut(
        id=str(t.id),
        role=t.role,
        content=t.content or "",
        tool_call=t.tool_call,
        tool_result=t.tool_result,
        created_at=t.created_at.isoformat(),
    )


def _serialize_conv(
    c: models.Conversation, turns: list[models.ConversationTurn]
) -> ConversationOut:
    return ConversationOut(
        id=str(c.id),
        user_id=str(c.user_id),
        plan_id=str(c.plan_id) if c.plan_id else None,
        title=c.title,
        summary=c.summary,
        created_at=c.created_at.isoformat(),
        updated_at=c.updated_at.isoformat(),
        turns=[_serialize_turn(t) for t in turns],
    )


def _load_conversation(s: Session, conv_id: UUID, user_id: UUID) -> models.Conversation:
    c = s.get(models.Conversation, conv_id)
    if c is None or c.user_id != user_id or c.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return c


def _plan_context(s: Session, plan_id: UUID | None) -> dict[str, Any] | None:
    if plan_id is None:
        return None
    plan = s.get(models.Plan, plan_id)
    if plan is None:
        return None
    return {
        "plan_id": str(plan.id),
        "plan_date": plan.plan_date.isoformat(),
        "status": plan.status,
        "blocks": list(plan.blocks or []),
    }


def _user_context(s: Session, user: models.User) -> dict[str, Any]:
    """Profile + latest metrics + active goals — enough for the assistant to
    answer body-data questions ('what's my protein target?') without a tool call.
    Targets are computed here so the LLM doesn't have to.
    """
    metric = s.execute(
        select(models.UserMetric)
        .where(
            models.UserMetric.user_id == user.id,
        )
        .order_by(models.UserMetric.effective_date.desc())
        .limit(1)
    ).scalar_one_or_none()

    goals = (
        s.execute(
            select(models.Goal)
            .where(
                models.Goal.user_id == user.id,
                models.Goal.active.is_(True),
                models.Goal.deleted_at.is_(None),
            )
            .order_by(models.Goal.priority)
        )
        .scalars()
        .all()
    )

    body_weight = (
        float(metric.bodyweight_kg) if metric and metric.bodyweight_kg is not None else None
    )
    calorie_target = metric.calorie_target if metric else None
    # Simple, defensible defaults the assistant can cite. 1.6 g protein/kg is
    # the mid-range for active adults; 30 ml/kg water is a common rule of thumb.
    derived: dict[str, Any] = {}
    if body_weight:
        derived["protein_target_g"] = round(body_weight * 1.6, 1)
        derived["water_target_ml"] = int(round(body_weight * 30))

    return {
        "name": user.name,
        "tz": user.tz,
        "domains": list(user.domains or []),
        "difficulty": dict(user.difficulty or {}),
        "wake_time": user.wake_time.isoformat() if user.wake_time else None,
        "current_metrics": {
            "bodyweight_kg": body_weight,
            "calorie_target": calorie_target,
        }
        if (body_weight or calorie_target)
        else None,
        "derived_targets": derived or None,
        "active_goals": [
            {
                "domain": g.domain,
                "title": g.title,
                "priority": g.priority,
                "success_metric": g.success_metric,
            }
            for g in goals
        ],
    }


def _run_modify(
    s: Session, user: models.User, plan: models.Plan, user_note: str
) -> tuple[models.Plan | None, str | None]:
    """Run negotiation with the assistant's user_note and persist a preview.

    Returns (preview_plan, error_message). Preview is None when the planner
    failed or returned nothing committable.
    """
    from ..graph.negotiation import run_negotiation
    from ..services.persistence import _load_planner_inputs

    try:
        inputs = _load_planner_inputs(s, user, plan.plan_date)
        inputs.pop("prior_plan", None)
        inputs["user_note"] = user_note
        result = run_negotiation(**inputs)
    except Exception as exc:  # noqa: BLE001
        log.exception("chat.modify: negotiation failed: %s", exc)
        return None, f"Planner unavailable: {exc}"

    new_plan = result.get("plan")
    if new_plan is None:
        return None, "Planner returned no alternative."

    snapshot = result.get("scoring_snapshot") or {}
    preview = models.Plan(
        user_id=user.id,
        plan_date=plan.plan_date,
        status="preview",
        blocks=[
            b.model_dump(mode="json") if hasattr(b, "model_dump") else b for b in new_plan.blocks
        ],
        decisions=[
            d.model_dump(mode="json") if hasattr(d, "model_dump") else d
            for d in (new_plan.decisions or [])
        ],
        iterations=int(result.get("turn", 0)),
        plan_version=snapshot.get("plan_version") or plan.plan_version,
        scoring=snapshot or None,
        supersedes=plan.id,
    )
    s.add(preview)
    s.flush()
    return preview, None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreateIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> ConversationOut:
    if payload.plan_id is not None:
        plan = s.get(models.Plan, payload.plan_id)
        if plan is None or plan.user_id != user_id:
            raise HTTPException(status_code=404, detail="Plan not found")
    conv = models.Conversation(
        user_id=user_id,
        plan_id=payload.plan_id,
        title=payload.title,
    )
    s.add(conv)
    s.commit()
    s.refresh(conv)
    return _serialize_conv(conv, [])


@router.get("", response_model=ConversationListOut)
def list_conversations(
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> ConversationListOut:
    rows = (
        s.execute(
            select(models.Conversation)
            .where(
                models.Conversation.user_id == user_id,
                models.Conversation.deleted_at.is_(None),
            )
            .order_by(models.Conversation.updated_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    items: list[ConversationSummary] = []
    for c in rows:
        last = s.execute(
            select(models.ConversationTurn)
            .where(
                models.ConversationTurn.conversation_id == c.id,
            )
            .order_by(models.ConversationTurn.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        preview = None
        if last is not None:
            preview = (last.content or "").strip()[:120] or None
        items.append(
            ConversationSummary(
                id=str(c.id),
                title=c.title,
                plan_id=str(c.plan_id) if c.plan_id else None,
                updated_at=c.updated_at.isoformat(),
                last_message_preview=preview,
            )
        )
    return ConversationListOut(items=items)


@router.get("/{conv_id}", response_model=ConversationOut)
def get_conversation(
    conv_id: UUID,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> ConversationOut:
    conv = _load_conversation(s, conv_id, user_id)
    turns = (
        s.execute(
            select(models.ConversationTurn)
            .where(
                models.ConversationTurn.conversation_id == conv.id,
            )
            .order_by(models.ConversationTurn.created_at)
        )
        .scalars()
        .all()
    )
    return _serialize_conv(conv, list(turns))


@router.delete("/{conv_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conv_id: UUID,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> None:
    conv = _load_conversation(s, conv_id, user_id)
    conv.deleted_at = datetime.now(UTC)
    s.commit()


@router.post("/{conv_id}/messages", response_model=MessageOut)
@limiter.limit("30/hour")
def send_message(
    request: Request,
    conv_id: UUID,
    payload: MessageIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> MessageOut:
    conv = _load_conversation(s, conv_id, user_id)
    user = s.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    # 1. Persist user turn first so it survives any later failure.
    user_turn = models.ConversationTurn(
        conversation_id=conv.id,
        role="user",
        content=payload.text,
    )
    s.add(user_turn)
    s.flush()

    # 2. Build LLM context from prior turns.
    prior = (
        s.execute(
            select(models.ConversationTurn)
            .where(
                models.ConversationTurn.conversation_id == conv.id,
                models.ConversationTurn.id != user_turn.id,
            )
            .order_by(models.ConversationTurn.created_at)
        )
        .scalars()
        .all()
    )
    history = [
        {"role": t.role, "content": t.content or ""}
        for t in prior
        if t.role in ("user", "assistant")
    ]

    plan_ctx = _plan_context(s, conv.plan_id)
    user_ctx = _user_context(s, user)

    # 3. Call the assistant.
    try:
        decision = assistant.respond(
            history=history,
            user_message=payload.text,
            plan_context=plan_ctx,
            user_context=user_ctx,
            summary=conv.summary,
            user_name=user.name,
        )
    except Exception as exc:  # noqa: BLE001
        s.rollback()
        log.exception("chat: assistant failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"Assistant unavailable: {exc}") from exc

    # 4. Persist assistant turn.
    asst_turn = models.ConversationTurn(
        conversation_id=conv.id,
        role="assistant",
        content=decision.get("text", ""),
        tool_call=(
            {"name": "modify_plan", "args": {"user_note": decision["user_note"]}}
            if decision["action"] == "modify_plan"
            else None
        ),
    )
    s.add(asst_turn)
    s.flush()

    # 5. If modify_plan, run the negotiator and append a tool turn.
    tool_turn_obj: models.ConversationTurn | None = None
    proposed_plan_id: str | None = None
    if decision["action"] == "modify_plan":
        if conv.plan_id is None:
            tool_turn_obj = models.ConversationTurn(
                conversation_id=conv.id,
                role="tool",
                content="No plan is pinned to this conversation, so I can't modify one. "
                "Open a plan from Today and start a chat from there.",
                tool_result={"error": "no_plan_pinned"},
            )
            s.add(tool_turn_obj)
        else:
            plan = s.get(models.Plan, conv.plan_id)
            if plan is None:
                tool_turn_obj = models.ConversationTurn(
                    conversation_id=conv.id,
                    role="tool",
                    content="The pinned plan no longer exists.",
                    tool_result={"error": "plan_missing"},
                )
                s.add(tool_turn_obj)
            else:
                preview, err = _run_modify(s, user, plan, decision["user_note"])
                if preview is not None:
                    proposed_plan_id = str(preview.id)
                    tool_turn_obj = models.ConversationTurn(
                        conversation_id=conv.id,
                        role="tool",
                        content=f"Proposed an alternative for {plan.plan_date.isoformat()}. "
                        "Review the diff and accept if it looks right.",
                        tool_result={
                            "proposed_plan_id": proposed_plan_id,
                            "blocks": list(preview.blocks or []),
                            "decisions": list(preview.decisions or []),
                            "supersedes": str(plan.id),
                        },
                    )
                    s.add(tool_turn_obj)
                else:
                    tool_turn_obj = models.ConversationTurn(
                        conversation_id=conv.id,
                        role="tool",
                        content=f"Couldn't generate an alternative: {err}",
                        tool_result={"error": err},
                    )
                    s.add(tool_turn_obj)
        s.flush()

    # 6. Touch updated_at, optional title backfill.
    conv.updated_at = datetime.now(UTC)
    if not conv.title:
        conv.title = payload.text[:60] + ("…" if len(payload.text) > 60 else "")
    s.commit()
    s.refresh(user_turn)
    s.refresh(asst_turn)
    if tool_turn_obj is not None:
        s.refresh(tool_turn_obj)

    return MessageOut(
        user_turn=_serialize_turn(user_turn),
        assistant_turn=_serialize_turn(asst_turn),
        tool_turn=_serialize_turn(tool_turn_obj) if tool_turn_obj else None,
        proposed_plan_id=proposed_plan_id,
    )


__all__ = ["router"]
