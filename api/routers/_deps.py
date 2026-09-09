"""Shared FastAPI dependencies for routers.

- `current_user_id`: resolves the caller's UUID from either:
    1. `Authorization: Bearer <jwt>` (preferred — issued by /auth/login)
    2. `X-User-Id` header (dev fallback per api_contract.md §0; only
       active when `app_env` is "dev" or "test" AND
       `settings.allow_dev_auth_bypass` is explicitly true — double
       opt-in so a misconfigured deploy can't leave it live).
- `db_session`: per-request SQLAlchemy session — yielded so it auto-closes.
- `problem_response`: RFC 7807 Problem Details builder.
- `is_jti_revoked` / `revoke_jti`: Redis-backed token revocation, checked
  on every bearer-token decode and populated by POST /auth/logout.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from uuid import UUID

import jwt
from fastapi import Header, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..config import settings
from ..db.session import SessionLocal
from ..services.redis_client import get_redis
from ..services.redis_client import key as redis_key

log = logging.getLogger(__name__)


def _revoked_key(jti: str) -> str:
    return redis_key("revoked_jti", jti)


def is_jti_revoked(jti: str) -> bool:
    try:
        return get_redis().exists(_revoked_key(jti)) == 1
    except Exception:  # noqa: BLE001
        # Fail OPEN on Redis errors: revocation is defense-in-depth on top
        # of the JWT signature+expiry check below, not the primary auth
        # guarantee. Failing closed here would turn a Redis blip into a
        # full auth outage for every logged-in user.
        log.warning("jti revocation check failed; failing open")
        return False


def revoke_jti(jti: str, ttl_seconds: int) -> None:
    get_redis().setex(_revoked_key(jti), max(ttl_seconds, 1), "1")


def _decode_bearer(token: str) -> UUID:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_alg])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token expired",
        ) from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid token",
        ) from exc
    jti = payload.get("jti")
    if jti and is_jti_revoked(jti):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token revoked",
        )
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token missing sub",
        )
    try:
        return UUID(str(sub))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token sub is not a UUID",
        ) from exc


def current_user_id(
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> UUID:
    """Resolve the caller's UUID. Prefer JWT; fall back to X-User-Id in dev."""
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authorization must be 'Bearer <token>'",
            )
        return _decode_bearer(token)

    # Dev fallback — requires an allow-listed env AND an explicit opt-in
    # flag, not just "not prod". Prevents a misconfigured app_env from
    # silently leaving auth bypassed.
    if x_user_id and settings.app_env in {"dev", "test"} and settings.allow_dev_auth_bypass:
        try:
            return UUID(x_user_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"X-User-Id is not a valid UUID: {exc}",
            ) from exc

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
    )


def db_session() -> Iterator[Session]:
    """Yield a request-scoped SQLAlchemy session; rolls back on exception."""
    s = SessionLocal()
    try:
        yield s
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


# RFC 7807 ----------------------------------------------------------------


def problem_response(
    *,
    status_code: int,
    title: str,
    detail: str | None = None,
    instance: str | None = None,
    type_: str = "about:blank",
    extras: dict | None = None,
) -> JSONResponse:
    body = {"type": type_, "title": title, "status": status_code}
    if detail:
        body["detail"] = detail
    if instance:
        body["instance"] = instance
    if extras:
        body.update(extras)
    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type="application/problem+json",
    )


__all__ = [
    "current_user_id",
    "db_session",
    "problem_response",
    "is_jti_revoked",
    "revoke_jti",
]
