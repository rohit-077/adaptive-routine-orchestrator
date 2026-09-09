"""user auth — add email/password_hash/name; relax wake_time + domains defaults.

Revision ID: 0003_user_auth
Revises: 0002_push_subscriptions
Create Date: 2026-05-05

The signup flow creates a `users` row before onboarding, so columns that
onboarding fills in (`wake_time`, `domains`) must be nullable / defaulted
here. `email` is unique but nullable for backwards compatibility with
seed users / X-User-Id dev rows that pre-date auth.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_user_auth"
down_revision = "0002_push_subscriptions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("name", sa.Text(), nullable=True))
    op.create_unique_constraint("uq_users_email", "users", ["email"])

    # Onboarding fills these; they must be optional at signup time.
    op.alter_column("users", "wake_time", existing_type=sa.Time(), nullable=True)
    op.alter_column(
        "users",
        "domains",
        existing_type=sa.dialects.postgresql.ARRAY(sa.Text()),
        nullable=False,
        server_default=sa.text("'{}'::text[]"),
    )


def downgrade() -> None:
    op.alter_column(
        "users",
        "domains",
        existing_type=sa.dialects.postgresql.ARRAY(sa.Text()),
        nullable=False,
        server_default=None,
    )
    op.alter_column("users", "wake_time", existing_type=sa.Time(), nullable=False)
    op.drop_constraint("uq_users_email", "users", type_="unique")
    op.drop_column("users", "name")
    op.drop_column("users", "password_hash")
    op.drop_column("users", "email")
