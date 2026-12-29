"""create analysis jobs and outbox

Revision ID: d12026d00104
Revises: c92026d00103
Create Date: 2026-12-29 17:35:49.593379

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d12026d00104"
down_revision: Union[str, Sequence[str], None] = "c92026d00103"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_unique_constraint(
        "uq_memberships_org_membership_user",
        "organization_memberships",
        ["organization_id", "membership_id", "user_id"],
    )
    op.create_table(
        "analysis_jobs",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.BigInteger(), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("requested_by_membership_id", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column(
            "status", sa.Text(), server_default=sa.text("'queued'"), nullable=False
        ),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'queued' AND started_at IS NULL AND completed_at IS NULL AND error_code IS NULL) OR (status = 'running' AND started_at IS NOT NULL AND completed_at IS NULL AND error_code IS NULL) OR (status = 'completed' AND started_at IS NOT NULL AND completed_at IS NOT NULL AND error_code IS NULL) OR (status = 'failed' AND completed_at IS NOT NULL AND error_code IS NOT NULL)",
            name="ck_analysis_jobs_lifecycle",
        ),
        sa.CheckConstraint(
            "char_length(idempotency_key) BETWEEN 1 AND 128 AND idempotency_key !~ '[^[:graph:]]'",
            name="ck_analysis_jobs_idempotency_key",
        ),
        sa.CheckConstraint(
            "error_code IS NULL OR error_code IN ('dispatch_failed', 'access_denied', 'ticket_unavailable', 'stale_ticket', 'suggestion_refused', 'suggestion_incomplete', 'suggestion_invalid', 'token_limit', 'provider_error', 'outcome_unknown', 'internal_error')",
            name="ck_analysis_jobs_error_code",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_analysis_jobs_status",
        ),
        sa.CheckConstraint(
            "(started_at IS NULL OR started_at >= created_at) AND (completed_at IS NULL OR completed_at >= coalesce(started_at, created_at))",
            name="ck_analysis_jobs_chronology",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "requested_by_membership_id", "user_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.membership_id",
                "organization_memberships.user_id",
            ],
            name="fk_analysis_jobs_requester_membership",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ticket_id"],
            ["tickets.organization_id", "tickets.ticket_id"],
            name="fk_analysis_jobs_ticket",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("job_id", name="pk_analysis_jobs"),
        sa.UniqueConstraint(
            "organization_id", "job_id", name="uq_analysis_jobs_org_job"
        ),
        sa.UniqueConstraint(
            "organization_id",
            "user_id",
            "idempotency_key",
            name="uq_analysis_jobs_org_user_idempotency_key",
        ),
    )
    op.create_index(
        "ix_analysis_jobs_org_created",
        "analysis_jobs",
        ["organization_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_analysis_jobs_org_user_created",
        "analysis_jobs",
        ["organization_id", "user_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "analysis_outbox",
        sa.Column("outbox_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.BigInteger(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column(
            "dispatch_state",
            sa.Text(),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "attempts", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(dispatch_state = 'claimed' AND claim_token IS NOT NULL AND lease_until IS NOT NULL) OR (dispatch_state <> 'claimed' AND claim_token IS NULL AND lease_until IS NULL)",
            name="ck_analysis_outbox_claim",
        ),
        sa.CheckConstraint(
            "(dispatch_state = 'pending' AND attempts BETWEEN 0 AND 2) OR (dispatch_state <> 'pending' AND attempts BETWEEN 1 AND 3)",
            name="ck_analysis_outbox_attempts",
        ),
        sa.CheckConstraint(
            "(dispatch_state = 'published') = (published_at IS NOT NULL) AND (published_at IS NULL OR published_at >= created_at)",
            name="ck_analysis_outbox_publication",
        ),
        sa.CheckConstraint(
            "(last_error_code IS NULL OR last_error_code IN ('broker_unavailable', 'publish_error', 'lease_expired')) AND (dispatch_state <> 'failed' OR last_error_code IS NOT NULL) AND (dispatch_state <> 'published' OR last_error_code IS NULL)",
            name="ck_analysis_outbox_error",
        ),
        sa.CheckConstraint(
            "dispatch_state IN ('pending', 'claimed', 'published', 'failed')",
            name="ck_analysis_outbox_state",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["analysis_jobs.organization_id", "analysis_jobs.job_id"],
            name="fk_analysis_outbox_job",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("outbox_id", name="pk_analysis_outbox"),
        sa.UniqueConstraint("job_id", name="uq_analysis_outbox_job"),
    )
    op.create_index(
        "ix_analysis_outbox_due",
        "analysis_outbox",
        ["dispatch_state", "next_attempt_at"],
        unique=False,
    )
    op.create_index(
        "ix_analysis_outbox_lease",
        "analysis_outbox",
        ["dispatch_state", "lease_until"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_analysis_outbox_lease", table_name="analysis_outbox")
    op.drop_index("ix_analysis_outbox_due", table_name="analysis_outbox")
    op.drop_table("analysis_outbox")
    op.drop_index("ix_analysis_jobs_org_user_created", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_org_created", table_name="analysis_jobs")
    op.drop_table("analysis_jobs")
    op.drop_constraint(
        "uq_memberships_org_membership_user", "organization_memberships", type_="unique"
    )
