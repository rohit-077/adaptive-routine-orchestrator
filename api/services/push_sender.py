"""Web Push sender — delivers payloads to active push_subscriptions.

Spec: api_contract.md §8 + data_model.md §1.19.

Behaviour:
  - VAPID keys present (settings.vapid_public_key/_private_key/_subject) → use
    `pywebpush` to encrypt + POST to each subscription's endpoint.
  - VAPID keys missing → log-only mode: marks the row's `last_success_at` so
    the scheduler can dev-trace deliveries without configuring real keys.
  - Endpoint returns 404/410 → soft-revoke the row (active=false, revoked_at=now).
  - Endpoint returns 4xx/5xx → record `last_error`, leave row active.

The scheduler's nudge job calls `send_to_user(user_id, payload)`; this module
fan-outs across the user's active subscriptions and writes `notifications_log`
once per delivery attempt.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import models
from ..db.session import SessionLocal

log = logging.getLogger(__name__)

try:
    from pywebpush import WebPushException, webpush  # type: ignore

    _HAS_PYWEBPUSH = True
except ImportError:
    _HAS_PYWEBPUSH = False
    webpush = None
    WebPushException = Exception


def _vapid_configured() -> bool:
    return bool(settings.vapid_public_key and settings.vapid_private_key)


def _vapid_claims() -> dict[str, str]:
    return {"sub": settings.vapid_subject}


def _record_log(
    s: Session,
    user_id: UUID,
    kind: str,
    sent: bool,
    drop_reason: str | None,
    body_preview: str | None,
) -> None:
    s.add(
        models.NotificationLog(
            user_id=user_id,
            kind=kind,
            sent=sent,
            drop_reason=drop_reason,
            body_preview=(body_preview or "")[:200] or None,
        )
    )


def send_to_user(
    user_id: UUID,
    *,
    kind: str,
    payload: dict[str, Any],
) -> dict[str, int]:
    """Deliver `payload` to every active subscription for `user_id`.

    Returns counts: `{"sent": n, "failed": n, "revoked": n}`. Always writes
    one `notifications_log` row per subscription attempted (sent or dropped).
    """
    body = json.dumps(payload, separators=(",", ":"))
    sent = failed = revoked = 0

    with SessionLocal() as s:
        subs = (
            s.execute(
                select(models.PushSubscription).where(
                    models.PushSubscription.user_id == user_id,
                    models.PushSubscription.active.is_(True),
                    models.PushSubscription.revoked_at.is_(None),
                )
            )
            .scalars()
            .all()
        )

        if not subs:
            _record_log(
                s,
                user_id,
                kind,
                sent=False,
                drop_reason="no_active_subscriptions",
                body_preview=body,
            )
            s.commit()
            return {"sent": 0, "failed": 0, "revoked": 0}

        for sub in subs:
            try:
                if _HAS_PYWEBPUSH and _vapid_configured():
                    webpush(
                        subscription_info={
                            "endpoint": sub.endpoint,
                            "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                        },
                        data=body,
                        vapid_private_key=settings.vapid_private_key,
                        vapid_claims=_vapid_claims(),
                    )
                    sub.last_success_at = datetime.now(UTC)
                    sub.last_error = None
                    sent += 1
                    _record_log(s, user_id, kind, sent=True, drop_reason=None, body_preview=body)
                else:
                    # Dev mode: no real delivery, but stamp success so we can
                    # see the scheduler is reaching this row.
                    reason = "vapid_not_configured" if _HAS_PYWEBPUSH else "pywebpush_not_installed"
                    sub.last_success_at = datetime.now(UTC)
                    sub.last_error = f"dry_run:{reason}"
                    sent += 1
                    log.info(
                        "push.send DRY user=%s sub=%s kind=%s reason=%s",
                        user_id,
                        sub.id,
                        kind,
                        reason,
                    )
                    _record_log(s, user_id, kind, sent=False, drop_reason=reason, body_preview=body)
            except WebPushException as exc:  # type: ignore[misc]
                status_code = getattr(getattr(exc, "response", None), "status_code", None)
                if status_code in (404, 410):
                    sub.active = False
                    sub.revoked_at = datetime.now(UTC)
                    sub.last_error = f"{status_code}:{exc!s}"[:500]
                    revoked += 1
                    _record_log(
                        s,
                        user_id,
                        kind,
                        sent=False,
                        drop_reason=f"endpoint_gone_{status_code}",
                        body_preview=body,
                    )
                    log.info(
                        "push.send REVOKE user=%s sub=%s status=%s", user_id, sub.id, status_code
                    )
                else:
                    sub.last_error = f"{status_code or 'err'}:{exc!s}"[:500]
                    failed += 1
                    _record_log(
                        s,
                        user_id,
                        kind,
                        sent=False,
                        drop_reason=f"webpush_error_{status_code or 'unknown'}",
                        body_preview=body,
                    )
                    log.warning(
                        "push.send FAIL user=%s sub=%s status=%s", user_id, sub.id, status_code
                    )
            except Exception as exc:  # noqa: BLE001
                sub.last_error = f"unexpected:{exc!s}"[:500]
                failed += 1
                _record_log(
                    s, user_id, kind, sent=False, drop_reason="unexpected_error", body_preview=body
                )
                log.exception("push.send unexpected user=%s sub=%s: %s", user_id, sub.id, exc)

        s.commit()

    return {"sent": sent, "failed": failed, "revoked": revoked}


__all__ = ["send_to_user"]
