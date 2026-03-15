"""add session events and compactions

Revision ID: 0002
Revises: 0001
Create Date: 2026-03-14 00:00:00
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "session_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.session_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_session_events_session_id", "session_events", ["session_id"], unique=False)
    op.create_index("ix_session_events_event_type", "session_events", ["event_type"], unique=False)
    op.create_index("ix_session_events_session_seq", "session_events", ["session_id", "seq"], unique=True)
    op.create_index("ix_session_events_session_created", "session_events", ["session_id", "created_at"], unique=False)

    op.create_table(
        "session_compactions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("up_to_seq", sa.Integer(), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("token_estimate", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.session_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_session_compactions_session_id", "session_compactions", ["session_id"], unique=False)
    op.create_index("ix_session_compactions_session_seq", "session_compactions", ["session_id", "up_to_seq"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_session_compactions_session_seq", table_name="session_compactions")
    op.drop_index("ix_session_compactions_session_id", table_name="session_compactions")
    op.drop_table("session_compactions")

    op.drop_index("ix_session_events_session_created", table_name="session_events")
    op.drop_index("ix_session_events_session_seq", table_name="session_events")
    op.drop_index("ix_session_events_event_type", table_name="session_events")
    op.drop_index("ix_session_events_session_id", table_name="session_events")
    op.drop_table("session_events")
