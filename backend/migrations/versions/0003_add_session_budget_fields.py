"""add session budget fields

Revision ID: 0003
Revises: 0002
Create Date: 2026-03-14 00:30:00
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="45"))
    op.add_column("sessions", sa.Column("insight_quota_total", sa.Integer(), nullable=False, server_default="30"))
    op.add_column("sessions", sa.Column("insight_quota_remaining", sa.Integer(), nullable=False, server_default="30"))
    op.add_column("sessions", sa.Column("reserved_summary_calls", sa.Integer(), nullable=False, server_default="1"))
    op.add_column(
        "sessions",
        sa.Column("grace_clarifications_remaining", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("sessions", sa.Column("auto_insights_paused_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("sessions", "auto_insights_paused_until")
    op.drop_column("sessions", "grace_clarifications_remaining")
    op.drop_column("sessions", "reserved_summary_calls")
    op.drop_column("sessions", "insight_quota_remaining")
    op.drop_column("sessions", "insight_quota_total")
    op.drop_column("sessions", "duration_minutes")
