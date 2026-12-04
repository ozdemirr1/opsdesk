"""Add bounded notification dispatch lifecycle.
Revision ID: b82026d00102
Revises: a72026d00101
"""

import sqlalchemy as sa
from alembic import op

revision = "b82026d00102"
down_revision = "a72026d00101"
branch_labels = None
depends_on = None


def upgrade():
    for column in [
        sa.Column(
            "dispatch_state",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "attempts", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column(
            "total_attempts", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column(
            "replay_count", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("statement_timestamp()"),
        ),
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.Text(), nullable=True),
    ]:
        op.add_column("notification_events", column)
    for name, expression in [
        ("state", "dispatch_state IN ('pending', 'claimed', 'published', 'failed')"),
        (
            "attempts",
            "attempts BETWEEN 0 AND 3 AND total_attempts >= attempts AND replay_count >= 0",
        ),
        (
            "claim",
            "(dispatch_state = 'claimed' AND claim_token IS NOT NULL AND lease_until IS NOT NULL) OR (dispatch_state <> 'claimed' AND claim_token IS NULL AND lease_until IS NULL)",
        ),
        (
            "publication",
            "(dispatch_state = 'published' AND published_at IS NOT NULL) OR (dispatch_state <> 'published' AND published_at IS NULL)",
        ),
        ("pending_budget", "dispatch_state <> 'pending' OR attempts < 3"),
        (
            "error",
            "last_error_code IS NULL OR last_error_code IN ('broker_unavailable', 'publish_error', 'lease_expired')",
        ),
    ]:
        op.create_check_constraint(
            "ck_notification_dispatch_" + name, "notification_events", expression
        )
    op.create_index(
        "ix_notification_dispatch_due",
        "notification_events",
        ["dispatch_state", "next_attempt_at"],
    )
    op.create_index(
        "ix_notification_dispatch_lease",
        "notification_events",
        ["dispatch_state", "lease_until"],
    )


def downgrade():
    for name in ["due", "lease"]:
        op.drop_index(
            "ix_notification_dispatch_" + name, table_name="notification_events"
        )
    for name in [
        "state",
        "attempts",
        "claim",
        "publication",
        "pending_budget",
        "error",
    ]:
        op.drop_constraint(
            "ck_notification_dispatch_" + name, "notification_events", type_="check"
        )
    for name in [
        "last_error_code",
        "published_at",
        "lease_until",
        "claim_token",
        "next_attempt_at",
        "replay_count",
        "total_attempts",
        "attempts",
        "dispatch_state",
    ]:
        op.drop_column("notification_events", name)
