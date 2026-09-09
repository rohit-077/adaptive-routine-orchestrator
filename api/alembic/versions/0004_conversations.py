"""conversations + conversation_turns — chat assistant thread storage.

Revision ID: 0004_conversations
Revises: 0003_user_auth
Create Date: 2026-05-06

A conversation is a freeform chat thread between user and assistant. The
assistant may call tools (e.g. propose_plan_change) which materialise as
turns with role='tool'. `summary` holds the rolling compaction once the
turn count gets large enough to push older turns out of the LLM context.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0004_conversations"
down_revision = "0003_user_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column(
            "id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "plan_id",
            UUID(as_uuid=True),
            sa.ForeignKey("plans.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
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
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "idx_conversations_user_updated", "conversations", ["user_id", sa.text("updated_at DESC")]
    )

    op.create_table(
        "conversation_turns",
        sa.Column(
            "id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column(
            "conversation_id",
            UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.Text(), nullable=False),  # user | assistant | tool
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("tool_call", JSONB, nullable=True),
        sa.Column("tool_result", JSONB, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "role IN ('user','assistant','tool','system')",
            name="ck_conversation_turns_role",
        ),
    )
    op.create_index(
        "idx_conversation_turns_conv_created",
        "conversation_turns",
        ["conversation_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("idx_conversation_turns_conv_created", table_name="conversation_turns")
    op.drop_table("conversation_turns")
    op.drop_index("idx_conversations_user_updated", table_name="conversations")
    op.drop_table("conversations")
