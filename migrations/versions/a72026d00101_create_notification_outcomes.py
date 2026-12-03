"""Create logical notification events and durable simulation results.

Revision ID: a72026d00101
Revises: 84c2f9a17d60
"""

import sqlalchemy as sa
from alembic import op

revision = "a72026d00101"
down_revision = "84c2f9a17d60"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "notification_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.BigInteger(), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("event_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "ticket_id"],
            ["tickets.organization_id", "tickets.ticket_id"],
            name="fk_notification_events_ticket",
            ondelete="RESTRICT",
        ),
    )
    op.create_table(
        "notification_results",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("event_id"),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["notification_events.event_id"],
            name="fk_notification_results_event",
            ondelete="RESTRICT",
        ),
    )


def downgrade():
    op.drop_table("notification_results")
    op.drop_table("notification_events")
