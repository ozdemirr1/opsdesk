"""Create ticket suggestions with organization-scoped references.

Revision ID: c92026d00103
Revises: b82026d00102
"""

import sqlalchemy as sa
from alembic import op

revision = "c92026d00103"
down_revision = "b82026d00102"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ticket_suggestions",
        sa.Column(
            "suggestion_id", sa.BigInteger(), sa.Identity(always=True), nullable=False
        ),
        sa.Column("organization_id", sa.BigInteger(), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("suggested_priority", sa.Text(), nullable=False),
        sa.Column("original_priority", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("needs_human_review", sa.Boolean(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column(
            "review_status",
            sa.Text(),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("statement_timestamp()"),
            nullable=False,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_membership_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "(review_status = 'pending' AND reviewer_membership_id IS NULL "
            "AND reviewed_at IS NULL) OR "
            "(review_status IN ('accepted', 'rejected') "
            "AND reviewer_membership_id IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_ticket_suggestions_review",
        ),
        sa.CheckConstraint(
            "category IN ('authentication', 'account_preferences', 'notifications', 'ticket_management')",
            name="ck_ticket_suggestions_category",
        ),
        sa.CheckConstraint(
            "char_length(reason) BETWEEN 1 AND 300 AND reason ~ '[^[:space:]]'",
            name="ck_ticket_suggestions_reason",
        ),
        sa.CheckConstraint(
            "char_length(summary) BETWEEN 1 AND 500 AND summary ~ '[^[:space:]]'",
            name="ck_ticket_suggestions_summary",
        ),
        sa.CheckConstraint(
            "model ~ '[^[:space:]]'", name="ck_ticket_suggestions_model"
        ),
        sa.CheckConstraint(
            "original_priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_ticket_suggestions_original_priority",
        ),
        sa.CheckConstraint(
            "prompt_version ~ '[^[:space:]]'",
            name="ck_ticket_suggestions_prompt_version",
        ),
        sa.CheckConstraint(
            "suggested_priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_ticket_suggestions_suggested_priority",
        ),
        sa.CheckConstraint(
            "duration_ms >= 0", name="ck_ticket_suggestions_duration_ms"
        ),
        sa.CheckConstraint(
            "input_tokens >= 0", name="ck_ticket_suggestions_input_tokens"
        ),
        sa.CheckConstraint(
            "output_tokens >= 0", name="ck_ticket_suggestions_output_tokens"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reviewer_membership_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.membership_id",
            ],
            name="fk_ticket_suggestions_reviewer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ticket_id"],
            ["tickets.organization_id", "tickets.ticket_id"],
            name="fk_ticket_suggestions_ticket",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("suggestion_id", name="pk_ticket_suggestions"),
        sa.UniqueConstraint("job_id", name="uq_ticket_suggestions_job"),
    )
    op.create_index(
        "ix_ticket_suggestions_ticket_chronology",
        "ticket_suggestions",
        ["organization_id", "ticket_id", "created_at", "suggestion_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ticket_suggestions_ticket_chronology", table_name="ticket_suggestions"
    )
    op.drop_table("ticket_suggestions")
