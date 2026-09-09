"""IDOR spot-checks: a user must never read/modify/delete another user's
resources. The infra audit found every router's ownership check already
correct (`row.user_id != user_id -> 404`, not 403 — avoids leaking
existence) — these tests lock that behaviour in so a future change can't
quietly break it. Covers goals + constraints as representative CRUD
routers sharing the identical ownership-check pattern; plans is checked
separately since it's read-only from these routes."""

from __future__ import annotations

import pytest


@pytest.fixture()
def two_users(make_user):
    a = make_user(email="owner-a@example.com")
    b = make_user(email="owner-b@example.com")
    return a, b


def test_goal_not_visible_or_editable_by_other_user(client, two_users):
    (_, _, headers_a), (_, _, headers_b) = two_users

    created = client.post(
        "/api/v1/goals",
        json={"domain": "fitness", "title": "Run a 10k", "horizon": "month", "priority": 1},
        headers=headers_a,
    )
    assert created.status_code == 201
    goal_id = created.json()["id"]

    # B can't see it in their list.
    listed = client.get("/api/v1/goals", headers=headers_b)
    assert listed.status_code == 200
    assert all(g["id"] != goal_id for g in listed.json())

    # B can't patch it.
    patched = client.patch(
        f"/api/v1/goals/{goal_id}",
        json={"title": "Hijacked"},
        headers=headers_b,
    )
    assert patched.status_code == 404

    # B can't delete it.
    deleted = client.delete(f"/api/v1/goals/{goal_id}", headers=headers_b)
    assert deleted.status_code == 404

    # A still owns it, unmodified.
    still_a = client.get("/api/v1/goals", headers=headers_a)
    assert any(g["id"] == goal_id and g["title"] == "Run a 10k" for g in still_a.json())


def test_constraint_not_visible_or_editable_by_other_user(client, two_users):
    (_, _, headers_a), (_, _, headers_b) = two_users

    created = client.post(
        "/api/v1/constraints",
        json={
            "kind": "sleep",
            "spec": {"window_start": "23:00", "window_end": "07:00"},
            "hard": False,
        },
        headers=headers_a,
    )
    assert created.status_code == 201
    constraint_id = created.json()["id"]

    patched = client.patch(
        f"/api/v1/constraints/{constraint_id}",
        json={"spec": {"window_start": "22:00", "window_end": "06:00"}},
        headers=headers_b,
    )
    assert patched.status_code == 404

    deleted = client.delete(f"/api/v1/constraints/{constraint_id}", headers=headers_b)
    assert deleted.status_code == 404


def test_plan_not_readable_by_other_user(client, two_users, db_session):
    """/plans/{id} requires a real plan row — insert one directly rather
    than exercising the LLM-backed /plans/generate in a unit test."""
    from datetime import date

    from api.db import models

    (user_id_a, _, headers_a), (_, _, headers_b) = two_users

    plan = models.Plan(
        user_id=user_id_a,
        plan_date=date.today(),
        status="accepted",
        blocks=[],
        decisions=[],
        iterations=0,
        plan_version="test-v1",
    )
    db_session.add(plan)
    db_session.commit()
    db_session.refresh(plan)

    own = client.get(f"/api/v1/plans/{plan.id}", headers=headers_a)
    assert own.status_code == 200

    other = client.get(f"/api/v1/plans/{plan.id}", headers=headers_b)
    assert other.status_code == 404
