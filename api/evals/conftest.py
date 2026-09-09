"""Shared eval-suite fixtures and skip markers.

Spec: agent_prompts.md §8.

Each agent has its own test_*.py with 3-5 fixtures. Two tiers:

  - **Deterministic** tests (Constraint severity functions, Reflection-rule5
    guard, scoring math): always run.
  - **LLM-coupled** tests (Planner/Negotiator/Reflection LLM/Execution): require
    the relevant provider key. Skipped via `requires_*` markers below when the
    key is unset, so `pytest api/evals/` works locally without a full env.

Run just the cheap suite:           pytest api/evals/ -m "not llm"
Run the full live suite:            pytest api/evals/
Force-skip everything LLM:          pytest api/evals/ -m "not llm"
"""

from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from api.config import settings

FIX_DIR = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Provider gates
# ---------------------------------------------------------------------------


def _has_planner() -> bool:
    p = (settings.planner_provider or "").lower()
    if p == "azure":
        return bool(
            getattr(settings, "azure_openai_api_key", "")
            and getattr(settings, "azure_openai_endpoint", "")
        )
    return bool(getattr(settings, "openai_api_key", "") or os.getenv("OPENAI_API_KEY"))


def _has_groq() -> bool:
    return bool(getattr(settings, "groq_api_key", ""))


def _has_gemini() -> bool:
    return bool(getattr(settings, "gemini_api_key", ""))


requires_planner = pytest.mark.skipif(
    not _has_planner(),
    reason="Planner provider not configured (set AZURE_OPENAI_* or OPENAI_API_KEY)",
)

requires_groq = pytest.mark.skipif(
    not _has_groq(),
    reason="GROQ_API_KEY not set",
)

requires_gemini = pytest.mark.skipif(
    not _has_gemini(),
    reason="GEMINI_API_KEY not set",
)


# ---------------------------------------------------------------------------
# Reusable mini-objects
# ---------------------------------------------------------------------------


def _utc(h: int, m: int = 0, day_offset: int = 0) -> datetime:
    base = datetime.combine(
        date.today() + timedelta(days=day_offset),
        datetime.min.time(),
        tzinfo=UTC,
    )
    return base.replace(hour=h, minute=m)


@pytest.fixture
def user_profile() -> dict:
    return {
        "id": str(uuid4()),
        "tz": "UTC",
        "wake_time": "07:00",
        "domains": ["fitness", "sleep", "learning"],
        "notification_frequency": "medium",
    }


@pytest.fixture
def goal_fitness() -> dict:
    return {
        "id": str(uuid4()),
        "domain": "fitness",
        "title": "Run 3x a week",
        "horizon": "week",
        "priority": 3,
        "success_metric": "3 runs / week",
    }


@pytest.fixture
def goal_learning() -> dict:
    return {
        "id": str(uuid4()),
        "domain": "learning",
        "title": "Finish LangGraph course",
        "horizon": "month",
        "priority": 4,
        "success_metric": "10 lessons",
    }


@pytest.fixture
def constraint_sleep() -> dict:
    return {
        "id": str(uuid4()),
        "kind": "sleep",
        "spec": {"window_start": "23:00", "window_end": "07:00"},
        "hard": True,
        "source": "onboarding",
    }


@pytest.fixture
def make_block():
    """Factory: make_block(start_h, end_h, kind, title='...', goal_id=None)."""

    def _make(
        start_h: int,
        end_h: int,
        kind: str,
        *,
        title: str = "Block",
        goal_id: str | None = None,
        tags: list[str] | None = None,
        intensity: str | None = None,
    ):
        from api.schemas import Block

        return Block(
            start=_utc(start_h),
            end=_utc(end_h) if end_h > start_h else _utc(end_h, day_offset=1),
            kind=kind,
            title=title,
            goal_id=UUID(goal_id) if goal_id else None,
            reason="seeded for eval",
            tags=tags or [],
            intensity=intensity,
        )

    return _make


@pytest.fixture
def make_plan():
    """Factory: make_plan([blocks])."""

    def _make(blocks):
        from api.schemas import Plan

        return Plan(
            id=uuid4(),
            plan_date=date.today(),
            status="draft",
            blocks=blocks,
            decisions=[],
            iterations=0,
        )

    return _make
