"""widen checkins.mood constraint to 1..5

Revision ID: 0005_widen_checkin_mood
Revises: 0004_conversations
Create Date: 2026-05-12

Reflection UX shifted from 1-4 emoji to 1-5 emoji (bad → great). Motivation
is stored in note.answers; mood remains a first-class column so the
Reflection Agent can read it directly. Energy stays 1-4 (derived).
"""

from __future__ import annotations

from alembic import op

revision = "0005_widen_checkin_mood"
down_revision = "0004_conversations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_checkins_mood", "checkins", type_="check")
    op.create_check_constraint(
        "ck_checkins_mood",
        "checkins",
        "mood BETWEEN 1 AND 5",
    )


def downgrade() -> None:
    op.drop_constraint("ck_checkins_mood", "checkins", type_="check")
    op.create_check_constraint(
        "ck_checkins_mood",
        "checkins",
        "mood BETWEEN 1 AND 4",
    )
