"""Shared pytest fixtures for api/tests/.

Real Postgres, not SQLite: models.py uses Postgres-specific types
(TSTZRANGE, JSONB, ARRAY, gen_random_uuid() server defaults) that SQLite
can't represent — see docs/architecture/project_setup.md. Requires
DATABASE_URL to point at a throwaway Postgres instance: `docker-compose up
-d postgres` locally, or the GitHub Actions service container in
.github/workflows/ci.yml. REDIS_URL needs a reachable Redis too (rate
limiting, JWT revocation, the negotiation throttle all use it).

Migrations run once per test session. Each test gets its own SQLAlchemy
session bound to a savepoint that's rolled back on teardown — writes
(including route handlers' own `s.commit()` calls, which only close the
savepoint, not the outer transaction) never leak between tests or persist.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

# Must be set before `api.config` is imported by anything below.
os.environ.setdefault("JWT_SECRET", "test-only-secret-do-not-use-in-prod-x")
os.environ.setdefault("ALLOW_DEV_AUTH_BYPASS", "true")
os.environ.setdefault("APP_ENV", "test")

_REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session", autouse=True)
def _disable_rate_limiting() -> None:
    """The Milestone 1 rate limits (e.g. 5/hour on /auth/signup) are
    Redis-backed and keyed by client address — every TestClient request
    looks like it comes from the same address, so a real test run that
    signs up more than a handful of users (e.g. any test using two_users)
    trips them. Rate-limiting behavior itself has its own isolated
    mechanism test (see the Milestone 1 verification); these functional
    tests aren't exercising it, so disable it for the session.
    """
    from api.rate_limit import limiter

    limiter.enabled = False


@pytest.fixture(scope="session", autouse=True)
def _migrated_db() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "api/alembic.ini", "upgrade", "head"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        pytest.exit(
            "alembic upgrade head failed — is DATABASE_URL pointing at a "
            f"reachable, empty-or-current Postgres?\n{result.stdout}\n{result.stderr}"
        )


@pytest.fixture()
def db_session() -> Iterator[Session]:
    from sqlalchemy import event
    from sqlalchemy.orm import sessionmaker

    from api.db.session import engine

    connection = engine.connect()
    outer_trans = connection.begin()
    session_factory = sessionmaker(bind=connection)
    session = session_factory()
    session.begin_nested()

    @event.listens_for(session, "after_transaction_end")
    def _restart_savepoint(sess, trans):
        # Route handlers call s.commit(), which ends the SAVEPOINT — restart
        # it so writes still land inside the outer (never-committed)
        # transaction instead of escaping it.
        if trans.nested and not trans._parent.nested:
            sess.begin_nested()

    try:
        yield session
    finally:
        session.close()
        outer_trans.rollback()
        connection.close()


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    """FastAPI TestClient with the real app; DB session overridden to the
    per-test rolled-back transaction above."""
    from fastapi.testclient import TestClient

    from api.main import app
    from api.routers._deps import db_session as db_session_dep

    def _override():
        yield db_session

    app.dependency_overrides[db_session_dep] = _override
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(db_session_dep, None)


@pytest.fixture()
def make_user(client, db_session):
    """Signs up a fresh user and returns (user_id, token, auth_headers)."""
    import itertools

    counter = itertools.count()

    def _make(email: str | None = None, password: str = "correct-horse-battery-x"):
        email = email or f"test-user-{next(counter)}-{os.getpid()}@example.com"
        resp = client.post(
            "/api/v1/auth/signup",
            json={"email": email, "password": password, "name": "Test User"},
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        headers = {"Authorization": f"Bearer {body['token']}"}
        return body["user_id"], body["token"], headers

    return _make
