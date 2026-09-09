"""initial schema — all 17 tables per data_model.md §1.

Revision ID: 0001_initial
Create Date: 2026-04-30

Source of truth: docs/architecture/data_model.md §1.1–§1.18. The plans
table includes the §1.17 `scoring` column inline (the doc shows it as
ALTER TABLE for narrative clarity, but at repo init we collapse the
two into one CREATE TABLE).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

# revision identifiers, used by Alembic.
revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # -------------------------------------------------------------------
    # §1.1 users
    # -------------------------------------------------------------------
    op.create_table(
        "users",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("tz", sa.Text(), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("wake_time", sa.Time(), nullable=False),
        sa.Column("sleep_window", pg.TSTZRANGE(), nullable=True),
        sa.Column("domains", pg.ARRAY(sa.Text()), nullable=False),
        sa.Column("difficulty", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("notification_frequency", sa.Text(), nullable=False, server_default="medium"),
        sa.Column("paused_until", sa.Date(), nullable=True),
        sa.Column("onboarding_done", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "notification_frequency IN ('low','medium','high')",
            name="ck_users_notification_frequency",
        ),
    )

    # -------------------------------------------------------------------
    # §1.2 goals
    # -------------------------------------------------------------------
    op.create_table(
        "goals",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("horizon", sa.Text(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("success_metric", sa.Text(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("priority BETWEEN 1 AND 5", name="ck_goals_priority"),
    )
    op.create_index(
        "idx_goals_user_active",
        "goals",
        ["user_id"],
        postgresql_where=sa.text("active AND deleted_at IS NULL"),
    )

    # -------------------------------------------------------------------
    # §1.3 constraints
    # -------------------------------------------------------------------
    op.create_table(
        "constraints",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("spec", pg.JSONB(), nullable=False),
        sa.Column("hard", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("source", sa.Text(), nullable=False, server_default="user"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "idx_constraints_user",
        "constraints",
        ["user_id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # -------------------------------------------------------------------
    # §1.4 calendar_events
    # -------------------------------------------------------------------
    op.create_table(
        "calendar_events",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("external_id", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.Text(), nullable=False, server_default="manual"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_cal_user_range", "calendar_events", ["user_id", "starts_at", "ends_at"])
    op.create_index(
        "idx_cal_external",
        "calendar_events",
        ["user_id", "external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )

    # -------------------------------------------------------------------
    # §1.5 plans  (with §1.17 scoring column inlined)
    # -------------------------------------------------------------------
    op.create_table(
        "plans",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("plan_date", sa.Date(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("blocks", pg.JSONB(), nullable=False),
        sa.Column("decisions", pg.JSONB(), nullable=False),
        sa.Column("supersedes", pg.UUID(as_uuid=True), sa.ForeignKey("plans.id"), nullable=True),
        sa.Column("iterations", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("plan_version", sa.Text(), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("scoring", pg.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_plans_user_date", "plans", ["user_id", "plan_date"])
    op.create_index(
        "idx_plans_active",
        "plans",
        ["user_id", "plan_date"],
        unique=True,
        postgresql_where=sa.text("status = 'accepted'"),
    )

    # -------------------------------------------------------------------
    # §1.6 negotiation_turns
    # -------------------------------------------------------------------
    op.create_table(
        "negotiation_turns",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "plan_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("iteration", sa.Integer(), nullable=False),
        sa.Column("agent", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("input_state", pg.JSONB(), nullable=False),
        sa.Column("output", pg.JSONB(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=True),
        sa.Column("tokens_out", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_neg_plan", "negotiation_turns", ["plan_id", "iteration", "created_at"])

    # -------------------------------------------------------------------
    # §1.7 tasks
    # -------------------------------------------------------------------
    op.create_table(
        "tasks",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "plan_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("block_index", sa.Integer(), nullable=False),
        sa.Column("goal_id", pg.UUID(as_uuid=True), sa.ForeignKey("goals.id"), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="scheduled"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_tasks_user_day", "tasks", ["user_id", "starts_at"])
    op.create_index("idx_tasks_plan", "tasks", ["plan_id", "block_index"])

    # -------------------------------------------------------------------
    # §1.8 completions
    # -------------------------------------------------------------------
    op.create_table(
        "completions",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "task_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("follow_up", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_completions_user_time", "completions", ["user_id", "created_at"])

    # -------------------------------------------------------------------
    # §1.9 checkins
    # -------------------------------------------------------------------
    op.create_table(
        "checkins",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("checkin_date", sa.Date(), nullable=False),
        sa.Column("energy", sa.Integer(), nullable=True),
        sa.Column("mood", sa.Integer(), nullable=True),
        sa.Column("soreness", sa.Integer(), nullable=True),
        sa.Column("stress", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("energy BETWEEN 1 AND 4", name="ck_checkins_energy"),
        sa.CheckConstraint("mood BETWEEN 1 AND 4", name="ck_checkins_mood"),
        sa.CheckConstraint("soreness BETWEEN 0 AND 4", name="ck_checkins_soreness"),
        sa.CheckConstraint("stress BETWEEN 0 AND 4", name="ck_checkins_stress"),
    )
    op.create_index("idx_checkins_user_day", "checkins", ["user_id", "checkin_date"], unique=True)

    # -------------------------------------------------------------------
    # §1.10 insights
    # -------------------------------------------------------------------
    op.create_table(
        "insights",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("suggestion", sa.Text(), nullable=True),
        sa.Column("domain", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("evidence_ids", pg.ARRAY(pg.UUID(as_uuid=True)), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "idx_insights_user_active", "insights", ["user_id"], postgresql_where=sa.text("active")
    )

    # -------------------------------------------------------------------
    # §1.11 domain_patterns  (no FK — seed rows use all-zeros UUID)
    # -------------------------------------------------------------------
    op.create_table(
        "domain_patterns",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("user_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False, server_default=sa.text("1.0")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_patterns_user_domain", "domain_patterns", ["user_id", "domain"])

    # -------------------------------------------------------------------
    # §1.12 user_rule_overrides
    # -------------------------------------------------------------------
    op.create_table(
        "user_rule_overrides",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("rule_id", sa.Text(), nullable=False),
        sa.Column("tier", sa.Text(), nullable=False),
        sa.Column("disabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("tier IN ('soft','preferences')", name="ck_rule_override_tier"),
    )
    op.create_index(
        "idx_rule_override_unique", "user_rule_overrides", ["user_id", "rule_id"], unique=True
    )
    op.create_index("idx_rule_override_user_domain", "user_rule_overrides", ["user_id", "domain"])

    # -------------------------------------------------------------------
    # §1.13 tip_log
    # -------------------------------------------------------------------
    op.create_table(
        "tip_log",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tip_id", sa.Text(), nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("shown_on", sa.Date(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_tip_log_user_day", "tip_log", ["user_id", "shown_on"], unique=True)
    op.create_index("idx_tip_log_user_recent", "tip_log", ["user_id", "shown_on"])

    # -------------------------------------------------------------------
    # §1.14 notifications_log
    # -------------------------------------------------------------------
    op.create_table(
        "notifications_log",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("trigger_event", sa.Text(), nullable=True),
        sa.Column("sent", sa.Boolean(), nullable=False),
        sa.Column("drop_reason", sa.Text(), nullable=True),
        sa.Column("body_preview", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "idx_notif_user_kind_time", "notifications_log", ["user_id", "kind", "created_at"]
    )

    # -------------------------------------------------------------------
    # §1.15 daily_dynamic_state
    # -------------------------------------------------------------------
    op.create_table(
        "daily_dynamic_state",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("state_date", sa.Date(), nullable=False),
        sa.Column("multipliers", pg.JSONB(), nullable=False),
        sa.Column("rules_base", pg.JSONB(), nullable=False),
        sa.Column("llm_adjust", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("posture", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("rationale", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("signals", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("triggers", pg.JSONB(), nullable=False),
        sa.Column(
            "reflection_failed", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "idx_dyn_state_user_day", "daily_dynamic_state", ["user_id", "state_date"], unique=True
    )

    # -------------------------------------------------------------------
    # §1.16 weekly_penalty_rollup
    # -------------------------------------------------------------------
    op.create_table(
        "weekly_penalty_rollup",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("iso_week", sa.Text(), nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("streak_violations", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("extra_penalty", sa.Numeric(8, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("last_violation_date", sa.Date(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "idx_weekly_pen_unique",
        "weekly_penalty_rollup",
        ["user_id", "iso_week", "domain"],
        unique=True,
    )
    op.create_index("idx_weekly_pen_user_recent", "weekly_penalty_rollup", ["user_id", "iso_week"])

    # -------------------------------------------------------------------
    # §1.18 user_metrics
    # -------------------------------------------------------------------
    op.create_table(
        "user_metrics",
        sa.Column(
            "id",
            pg.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("bodyweight_kg", sa.Numeric(5, 2), nullable=True),
        sa.Column("calorie_target", sa.Integer(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False, server_default="user"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_metrics_user_date", "user_metrics", ["user_id", "effective_date"])


def downgrade() -> None:
    # Drop in reverse order to respect FKs.
    for tbl in (
        "user_metrics",
        "weekly_penalty_rollup",
        "daily_dynamic_state",
        "notifications_log",
        "tip_log",
        "user_rule_overrides",
        "domain_patterns",
        "insights",
        "checkins",
        "completions",
        "tasks",
        "negotiation_turns",
        "plans",
        "calendar_events",
        "constraints",
        "goals",
        "users",
    ):
        op.drop_table(tbl)
