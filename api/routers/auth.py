"""POST /api/v1/auth/{signup,login,logout} — email + password auth.

Returns `{user_id, token, onboarding_done}` on signup/login. The token is
a signed JWT (HS256, ttl per `settings.jwt_ttl_hours`) carrying `sub =
user_id` and a unique `jti`. Frontend stores it and sends
`Authorization: Bearer <jwt>` on every subsequent request. POST /logout
revokes the token's `jti` (Redis, TTL'd to the token's own remaining
lifetime) so it can't authenticate again even if it leaks post-sign-out —
see `is_jti_revoked` in `_deps.py`.

This is the MVP path. Not yet covered: email verification, password
reset, refresh tokens.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import bcrypt
import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import models
from ..rate_limit import limiter
from ._deps import current_user_id, db_session, revoke_jti

log = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str | None = Field(default=None, max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AuthOut(BaseModel):
    user_id: str
    token: str
    onboarding_done: bool
    email: str
    name: str | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def _issue_token(user_id: UUID) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "jti": uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.jwt_ttl_hours)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_alg)


def _normalize_email(email: str) -> str:
    return email.strip().lower()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post(
    "/signup",
    response_model=AuthOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account; returns a JWT.",
)
@limiter.limit("5/hour")
def signup(request: Request, payload: SignupIn, s: Session = Depends(db_session)) -> AuthOut:
    email = _normalize_email(payload.email)
    existing = s.execute(select(models.User).where(models.User.email == email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = models.User(
        email=email,
        password_hash=_hash_password(payload.password),
        name=(payload.name.strip() if payload.name else None) or None,
        onboarding_done=False,
    )
    s.add(user)
    s.flush()  # populate user.id from server default
    s.commit()
    s.refresh(user)
    log.info("auth.signup: user=%s email=%s", user.id, email)

    return AuthOut(
        user_id=str(user.id),
        token=_issue_token(user.id),
        onboarding_done=bool(user.onboarding_done),
        email=email,
        name=user.name,
    )


@router.post(
    "/login",
    response_model=AuthOut,
    summary="Exchange email + password for a JWT.",
)
@limiter.limit("5/minute")
def login(request: Request, payload: LoginIn, s: Session = Depends(db_session)) -> AuthOut:
    email = _normalize_email(payload.email)
    user = s.execute(select(models.User).where(models.User.email == email)).scalar_one_or_none()
    if (
        user is None
        or not user.password_hash
        or not _verify_password(
            payload.password,
            user.password_hash,
        )
    ):
        # Generic message — don't leak which half was wrong.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    log.info("auth.login: user=%s email=%s", user.id, email)
    return AuthOut(
        user_id=str(user.id),
        token=_issue_token(user.id),
        onboarding_done=bool(user.onboarding_done),
        email=email,
        name=user.name,
    )


@router.get(
    "/me",
    response_model=AuthOut,
    summary="Return the current user's identity (no new token).",
)
def auth_me(
    user_id: UUID = Depends(current_user_id),
    s: Session = Depends(db_session),
) -> AuthOut:
    user = s.get(models.User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )
    # Re-issue NOT done here — keep /me cheap, let the client refresh on its own.
    return AuthOut(
        user_id=str(user.id),
        token="",  # caller already has it
        onboarding_done=bool(user.onboarding_done),
        email=user.email or "",
        name=user.name,
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the current token so it can't authenticate again.",
)
def logout(authorization: str | None = Header(default=None)) -> None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_alg])
    except jwt.PyJWTError:
        return None  # already invalid/expired — nothing meaningful to revoke
    jti = payload.get("jti")
    exp = payload.get("exp")
    if not jti or not exp:
        return None
    ttl = int(exp - datetime.now(UTC).timestamp())
    if ttl > 0:
        revoke_jti(jti, ttl)
    return None


__all__ = ["router"]
