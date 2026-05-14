"""POST /api/v1/push/subscribe + DELETE /api/v1/push/subscribe/{id}.

Spec: api_contract.md §8 + data_model.md §1.19.

Soft-delete only — DELETE sets `active=false` + `revoked_at=now()` so we
preserve the join-target for `notifications_log`. Re-subscribing from the
same browser upserts on the partial unique (user_id, endpoint) WHERE
`revoked_at IS NULL`.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..db import models
from ._deps import current_user_id, db_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/push", tags=["push"])


class _SubKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=512)
    auth: str = Field(min_length=1, max_length=512)


class SubscribeIn(BaseModel):
    endpoint: str = Field(min_length=1, max_length=2048)
    keys: _SubKeys
    user_agent: str | None = Field(default=None, max_length=512)


class SubscribeOut(BaseModel):
    subscription_id: str


@router.post("/subscribe", response_model=SubscribeOut,
             status_code=status.HTTP_201_CREATED)
def subscribe(
    payload: SubscribeIn,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> SubscribeOut:
    if s.get(models.User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")

    # Upsert against the partial unique index. If a same-user/same-endpoint row
    # exists and was previously revoked, we want to *un-revoke* it; the partial
    # index excludes those rows, so we look them up explicitly first.
    revoked = s.execute(
        select(models.PushSubscription).where(
            models.PushSubscription.user_id == user_id,
            models.PushSubscription.endpoint == payload.endpoint,
            models.PushSubscription.revoked_at.is_not(None),
        )
    ).scalar_one_or_none()
    if revoked is not None:
        revoked.p256dh = payload.keys.p256dh
        revoked.auth = payload.keys.auth
        revoked.user_agent = payload.user_agent
        revoked.active = True
        revoked.revoked_at = None
        revoked.last_error = None
        s.commit()
        return SubscribeOut(subscription_id=str(revoked.id))

    stmt = (
        pg_insert(models.PushSubscription)
        .values(
            user_id=user_id, endpoint=payload.endpoint,
            p256dh=payload.keys.p256dh, auth=payload.keys.auth,
            user_agent=payload.user_agent, active=True,
        )
        .on_conflict_do_update(
            index_elements=["user_id", "endpoint"],
            index_where=models.PushSubscription.revoked_at.is_(None),
            set_={
                "p256dh": payload.keys.p256dh,
                "auth": payload.keys.auth,
                "user_agent": payload.user_agent,
                "active": True,
                "last_error": None,
            },
        )
        .returning(models.PushSubscription.id)
    )
    sub_id = s.execute(stmt).scalar_one()
    s.commit()
    log.info("push.subscribe: user=%s sub=%s ua=%r",
             user_id, sub_id, payload.user_agent)
    return SubscribeOut(subscription_id=str(sub_id))


@router.delete("/subscribe/{subscription_id}",
               status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(
    subscription_id: UUID,
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> None:
    sub = s.get(models.PushSubscription, subscription_id)
    if sub is None or sub.user_id != user_id or sub.revoked_at is not None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    sub.active = False
    sub.revoked_at = datetime.now(timezone.utc)
    s.commit()
    log.info("push.unsubscribe: user=%s sub=%s", user_id, subscription_id)


__all__ = ["router"]
