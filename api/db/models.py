"""SQLAlchemy ORM models — Postgres schema per docs/architecture/data_model.md §1.

Source of truth: data_model.md (every column, index, and check constraint
mirrors §1.1 through §1.18). When the doc changes, update both the model
and the next Alembic migration.

Conventions:
  - UUID PKs everywhere (data_model.md §0 rule 2). Server default
    `gen_random_uuid()` so application code never invents IDs at write time.
  - All timestamps stored as TIMESTAMPTZ; rendered in user-local tz at the
    edge (rule 3).
  - Soft-delete via `deleted_at` on user-removable rows (rule 4).
  - `JSONB` for every doc-typed field (plans.blocks, plans.scoring,
    daily_dynamic_state.*, etc.) — agent outputs are stored raw (rule 1).

Not modelled here:
  - Pinecone vectors (separate store, see api/services/memory.py when wired)
  - Redis ephemeral state (≤72h TTL, see data_model.md §3)
"""

from __future__ import annotations

import uuid
from datetime import date as date_cls
from datetime import datetime, time
from typing import Any

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    Time,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSTZRANGE, UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base

# Server defaults that must round-trip through Alembic autogenerate.
_GEN_UUID = func.gen_random_uuid()
_NOW = func.now()


# ---------------------------------------------------------------------------
# §1.1 users
# ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    email: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    tz: Mapped[str] = mapped_column(Text, nullable=False, server_default="Asia/Kolkata")
    wake_time: Mapped[time] = mapped_column(Time, nullable=True)
    # TSTZRANGE — target in-bed → wake. Stored as a Range[datetime].
    sleep_window: Mapped[Any | None] = mapped_column(TSTZRANGE, nullable=True)
    domains: Mapped[list[str]] = mapped_column(
        ARRAY(Text),
        nullable=False,
        server_default="{}",
    )
    difficulty: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default="{}",
    )
    notification_frequency: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default="medium",
    )
    paused_until: Mapped[date_cls | None] = mapped_column(Date, nullable=True)
    onboarding_done: Mapped[bool] = mapped_column(
        nullable=False,
        server_default="false",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (
        CheckConstraint(
            "notification_frequency IN ('low','medium','high')",
            name="ck_users_notification_frequency",
        ),
    )


# ---------------------------------------------------------------------------
# §1.2 goals
# ---------------------------------------------------------------------------


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    horizon: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    success_metric: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_goals_priority"),
        Index(
            "idx_goals_user_active",
            "user_id",
            postgresql_where="active AND deleted_at IS NULL",
        ),
    )


# ---------------------------------------------------------------------------
# §1.3 constraints
# ---------------------------------------------------------------------------


class Constraint(Base):
    __tablename__ = "constraints"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    hard: Mapped[bool] = mapped_column(nullable=False, server_default="false")
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default="user")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "idx_constraints_user",
            "user_id",
            postgresql_where="deleted_at IS NULL",
        ),
    )


# ---------------------------------------------------------------------------
# §1.4 calendar_events
# ---------------------------------------------------------------------------


class CalendarEvent(Base):
    __tablename__ = "calendar_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default="manual")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (
        Index("idx_cal_user_range", "user_id", "starts_at", "ends_at"),
        Index(
            "idx_cal_external",
            "user_id",
            "external_id",
            unique=True,
            postgresql_where="external_id IS NOT NULL",
        ),
    )


# ---------------------------------------------------------------------------
# §1.5 plans  (+ §1.17 scoring column)
# ---------------------------------------------------------------------------


class Plan(Base):
    __tablename__ = "plans"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    plan_date: Mapped[date_cls] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    blocks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    decisions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    supersedes: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("plans.id"),
        nullable=True,
    )
    iterations: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    plan_version: Mapped[str] = mapped_column(Text, nullable=False)
    paused: Mapped[bool] = mapped_column(nullable=False, server_default="false")
    # §1.17 — added in same CREATE TABLE per the doc's "next migration" note.
    scoring: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index("idx_plans_user_date", "user_id", "plan_date"),
        Index(
            "idx_plans_active",
            "user_id",
            "plan_date",
            unique=True,
            postgresql_where="status = 'accepted'",
        ),
    )


# ---------------------------------------------------------------------------
# §1.6 negotiation_turns
# ---------------------------------------------------------------------------


class NegotiationTurn(Base):
    __tablename__ = "negotiation_turns"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("plans.id", ondelete="CASCADE"),
        nullable=False,
    )
    iteration: Mapped[int] = mapped_column(Integer, nullable=False)
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    input_state: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    output: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (Index("idx_neg_plan", "plan_id", "iteration", "created_at"),)


# ---------------------------------------------------------------------------
# §1.7 tasks
# ---------------------------------------------------------------------------


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("plans.id", ondelete="CASCADE"),
        nullable=False,
    )
    block_index: Mapped[int] = mapped_column(Integer, nullable=False)
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("goals.id"),
        nullable=True,
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="scheduled")
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index("idx_tasks_user_day", "user_id", "starts_at"),
        Index("idx_tasks_plan", "plan_id", "block_index"),
    )


# ---------------------------------------------------------------------------
# §1.8 completions
# ---------------------------------------------------------------------------


class Completion(Base):
    __tablename__ = "completions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    follow_up: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (Index("idx_completions_user_time", "user_id", "created_at"),)


# ---------------------------------------------------------------------------
# §1.9 checkins
# ---------------------------------------------------------------------------


class CheckIn(Base):
    __tablename__ = "checkins"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    checkin_date: Mapped[date_cls] = mapped_column(Date, nullable=False)
    energy: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mood: Mapped[int | None] = mapped_column(Integer, nullable=True)
    soreness: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stress: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (
        CheckConstraint("energy BETWEEN 1 AND 4", name="ck_checkins_energy"),
        CheckConstraint("mood BETWEEN 1 AND 5", name="ck_checkins_mood"),
        CheckConstraint("soreness BETWEEN 0 AND 4", name="ck_checkins_soreness"),
        CheckConstraint("stress BETWEEN 0 AND 4", name="ck_checkins_stress"),
        Index("idx_checkins_user_day", "user_id", "checkin_date", unique=True),
    )


# ---------------------------------------------------------------------------
# §1.10 insights
# ---------------------------------------------------------------------------


class Insight(Base):
    __tablename__ = "insights"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    suggestion: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(nullable=False)
    evidence_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)),
        nullable=False,
    )
    active: Mapped[bool] = mapped_column(nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (Index("idx_insights_user_active", "user_id", postgresql_where="active"),)


# ---------------------------------------------------------------------------
# §1.11 domain_patterns  (seed + user-derived; user_id all-zeros = seed)
# ---------------------------------------------------------------------------


class DomainPattern(Base):
    __tablename__ = "domain_patterns"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    # NOT a FK — seed rows use the all-zeros UUID and have no users row.
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    weight: Mapped[float] = mapped_column(nullable=False, server_default="1.0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (Index("idx_patterns_user_domain", "user_id", "domain"),)


# ---------------------------------------------------------------------------
# §1.12 user_rule_overrides
# ---------------------------------------------------------------------------


class UserRuleOverride(Base):
    __tablename__ = "user_rule_overrides"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    rule_id: Mapped[str] = mapped_column(Text, nullable=False)
    tier: Mapped[str] = mapped_column(Text, nullable=False)
    disabled: Mapped[bool] = mapped_column(nullable=False, server_default="true")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (
        CheckConstraint(
            "tier IN ('soft','preferences')",
            name="ck_rule_override_tier",
        ),
        Index("idx_rule_override_unique", "user_id", "rule_id", unique=True),
        Index("idx_rule_override_user_domain", "user_id", "domain"),
    )


# ---------------------------------------------------------------------------
# §1.13 tip_log
# ---------------------------------------------------------------------------


class TipLog(Base):
    __tablename__ = "tip_log"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    tip_id: Mapped[str] = mapped_column(Text, nullable=False)
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    shown_on: Mapped[date_cls] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (
        Index("idx_tip_log_user_day", "user_id", "shown_on", unique=True),
        Index("idx_tip_log_user_recent", "user_id", "shown_on"),
    )


# ---------------------------------------------------------------------------
# §1.14 notifications_log
# ---------------------------------------------------------------------------


class NotificationLog(Base):
    __tablename__ = "notifications_log"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    trigger_event: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent: Mapped[bool] = mapped_column(nullable=False)
    drop_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (Index("idx_notif_user_kind_time", "user_id", "kind", "created_at"),)


# ---------------------------------------------------------------------------
# §1.15 daily_dynamic_state
# ---------------------------------------------------------------------------


class DailyDynamicState(Base):
    __tablename__ = "daily_dynamic_state"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    state_date: Mapped[date_cls] = mapped_column(Date, nullable=False)
    multipliers: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    rules_base: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    llm_adjust: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default="{}",
    )
    posture: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default="{}",
    )
    rationale: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default="{}",
    )
    signals: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default="{}",
    )
    triggers: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    reflection_failed: Mapped[bool] = mapped_column(
        nullable=False,
        server_default="false",
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (Index("idx_dyn_state_user_day", "user_id", "state_date", unique=True),)


# ---------------------------------------------------------------------------
# §1.16 weekly_penalty_rollup
# ---------------------------------------------------------------------------


class WeeklyPenaltyRollup(Base):
    __tablename__ = "weekly_penalty_rollup"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    iso_week: Mapped[str] = mapped_column(Text, nullable=False)
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    streak_violations: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
    )
    extra_penalty: Mapped[float] = mapped_column(
        Numeric(8, 2),
        nullable=False,
        server_default="0",
    )
    last_violation_date: Mapped[date_cls | None] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (
        Index(
            "idx_weekly_pen_unique",
            "user_id",
            "iso_week",
            "domain",
            unique=True,
        ),
        Index("idx_weekly_pen_user_recent", "user_id", "iso_week"),
    )


# ---------------------------------------------------------------------------
# §1.18 user_metrics  (time-series body / target)
# ---------------------------------------------------------------------------


class UserMetric(Base):
    __tablename__ = "user_metrics"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    effective_date: Mapped[date_cls] = mapped_column(Date, nullable=False)
    bodyweight_kg: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    calorie_target: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default="user")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (Index("idx_metrics_user_date", "user_id", "effective_date"),)


# ---------------------------------------------------------------------------
# §1.19 push_subscriptions  (Web Push / VAPID)
# ---------------------------------------------------------------------------


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    p256dh: Mapped[str] = mapped_column(Text, nullable=False)
    auth: Mapped[str] = mapped_column(Text, nullable=False)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(nullable=False, server_default="true")
    last_success_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "idx_push_user_endpoint",
            "user_id",
            "endpoint",
            unique=True,
            postgresql_where="revoked_at IS NULL",
        ),
        Index(
            "idx_push_user_active",
            "user_id",
            postgresql_where="active AND revoked_at IS NULL",
        ),
    )


# ---------------------------------------------------------------------------
# Conversations + turns — chat assistant thread storage
# ---------------------------------------------------------------------------


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    plan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("plans.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (Index("idx_conversations_user_updated", "user_id", "updated_at"),)


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=_GEN_UUID,
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    tool_call: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    tool_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=_NOW,
    )

    __table_args__ = (
        Index("idx_conversation_turns_conv_created", "conversation_id", "created_at"),
        CheckConstraint(
            "role IN ('user','assistant','tool','system')",
            name="ck_conversation_turns_role",
        ),
    )


__all__ = [
    "User",
    "Goal",
    "Constraint",
    "CalendarEvent",
    "Plan",
    "NegotiationTurn",
    "Task",
    "Completion",
    "CheckIn",
    "Insight",
    "DomainPattern",
    "UserRuleOverride",
    "TipLog",
    "NotificationLog",
    "DailyDynamicState",
    "WeeklyPenaltyRollup",
    "UserMetric",
    "PushSubscription",
    "Conversation",
    "ConversationTurn",
]
