"""api/routers/auth.py — signup, login, /me, logout + revocation."""

from __future__ import annotations


def test_signup_returns_token_and_creates_user(client):
    resp = client.post(
        "/api/v1/auth/signup",
        json={"email": "new-user@example.com", "password": "correct-horse-battery-x"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "new-user@example.com"
    assert body["onboarding_done"] is False
    assert body["token"]
    assert body["user_id"]


def test_signup_duplicate_email_rejected(client, make_user):
    _, _, _ = make_user(email="dupe@example.com")
    resp = client.post(
        "/api/v1/auth/signup",
        json={"email": "dupe@example.com", "password": "another-password-x"},
    )
    assert resp.status_code == 409


def test_signup_normalises_email_case_and_whitespace(client):
    resp = client.post(
        "/api/v1/auth/signup",
        json={"email": "  Mixed.Case@Example.com  ", "password": "correct-horse-battery-x"},
    )
    assert resp.status_code == 201
    assert resp.json()["email"] == "mixed.case@example.com"

    dup = client.post(
        "/api/v1/auth/signup",
        json={"email": "mixed.case@example.com", "password": "correct-horse-battery-x"},
    )
    assert dup.status_code == 409


def test_signup_rejects_short_password(client):
    resp = client.post(
        "/api/v1/auth/signup",
        json={"email": "short-pw@example.com", "password": "short"},
    )
    assert resp.status_code == 422


def test_login_success(client, make_user):
    email = "login-ok@example.com"
    make_user(email=email, password="correct-horse-battery-x")
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "correct-horse-battery-x"},
    )
    assert resp.status_code == 200
    assert resp.json()["token"]


def test_login_wrong_password_rejected(client, make_user):
    email = "login-wrong@example.com"
    make_user(email=email, password="correct-horse-battery-x")
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "totally-wrong-password"},
    )
    assert resp.status_code == 401


def test_login_unknown_email_rejected_generically(client, make_user):
    """Same 401 + message as a wrong password — don't leak which half failed."""
    email = "login-wrong@example.com"
    make_user(email=email, password="correct-horse-battery-x")
    wrong_pw = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "nope"},
    )
    unknown_email = client.post(
        "/api/v1/auth/login",
        json={"email": "does-not-exist@example.com", "password": "nope"},
    )
    assert wrong_pw.status_code == unknown_email.status_code == 401
    # RFC 7807 Problem Details: the message lands in "title" (see
    # problem_response() in _deps.py) — "detail" is only populated for
    # RequestValidationError, not a plain HTTPException(detail=<str>).
    assert wrong_pw.json()["title"] == unknown_email.json()["title"]


def test_me_requires_auth(client):
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401


def test_me_returns_current_identity(client, make_user):
    user_id, _, headers = make_user(email="me-check@example.com")
    resp = client.get("/api/v1/auth/me", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["user_id"] == user_id


def test_me_rejects_garbage_token(client):
    resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-real-jwt"},
    )
    assert resp.status_code == 401


def test_me_rejects_token_signed_with_wrong_secret(client):
    import jwt as pyjwt

    from api.config import settings

    bad_token = pyjwt.encode(
        {"sub": "11111111-1111-1111-1111-111111111111"},
        "a-completely-different-secret-value",
        algorithm=settings.jwt_alg,
    )
    resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {bad_token}"},
    )
    assert resp.status_code == 401


def test_logout_revokes_token(client, make_user):
    _, token, headers = make_user(email="logout-check@example.com")

    still_valid = client.get("/api/v1/auth/me", headers=headers)
    assert still_valid.status_code == 200

    out = client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 204

    after_logout = client.get("/api/v1/auth/me", headers=headers)
    assert after_logout.status_code == 401
    assert "revoked" in after_logout.json().get("title", "")


def test_logout_without_auth_header_is_a_noop(client):
    resp = client.post("/api/v1/auth/logout")
    assert resp.status_code == 204


def test_dev_bypass_header_works_when_no_bearer_token(client, make_user):
    """ALLOW_DEV_AUTH_BYPASS=true + APP_ENV=test (conftest defaults) — the
    X-User-Id fallback should authenticate as that user."""
    user_id, _, _ = make_user(email="dev-bypass@example.com")
    resp = client.get("/api/v1/auth/me", headers={"X-User-Id": user_id})
    assert resp.status_code == 200
    assert resp.json()["user_id"] == user_id
