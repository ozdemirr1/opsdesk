from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.db.base import Base


class TicketSuggestionRow(Base):
    __tablename__ = "ticket_suggestions"

    suggestion_id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ticket_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    job_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)

    summary: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_priority: Mapped[str] = mapped_column(Text, nullable=False)
    original_priority: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    needs_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False)

    model: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)

    review_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("statement_timestamp()"),
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reviewer_membership_id: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )

    __table_args__ = (
        PrimaryKeyConstraint("suggestion_id", name="pk_ticket_suggestions"),
        UniqueConstraint("job_id", name="uq_ticket_suggestions_job"),
        ForeignKeyConstraint(
            ["organization_id", "ticket_id"],
            ["tickets.organization_id", "tickets.ticket_id"],
            name="fk_ticket_suggestions_ticket",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewer_membership_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.membership_id",
            ],
            name="fk_ticket_suggestions_reviewer",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "char_length(summary) BETWEEN 1 AND 500 AND summary ~ '[^[:space:]]'",
            name="ck_ticket_suggestions_summary",
        ),
        CheckConstraint(
            "char_length(reason) BETWEEN 1 AND 300 AND reason ~ '[^[:space:]]'",
            name="ck_ticket_suggestions_reason",
        ),
        CheckConstraint(
            "category IN ('authentication', 'account_preferences', "
            "'notifications', 'ticket_management')",
            name="ck_ticket_suggestions_category",
        ),
        CheckConstraint(
            "suggested_priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_ticket_suggestions_suggested_priority",
        ),
        CheckConstraint(
            "original_priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_ticket_suggestions_original_priority",
        ),
        CheckConstraint("model ~ '[^[:space:]]'", name="ck_ticket_suggestions_model"),
        CheckConstraint(
            "prompt_version ~ '[^[:space:]]'",
            name="ck_ticket_suggestions_prompt_version",
        ),
        CheckConstraint("input_tokens >= 0", name="ck_ticket_suggestions_input_tokens"),
        CheckConstraint(
            "output_tokens >= 0", name="ck_ticket_suggestions_output_tokens"
        ),
        CheckConstraint("duration_ms >= 0", name="ck_ticket_suggestions_duration_ms"),
        CheckConstraint(
            "(review_status = 'pending' AND reviewer_membership_id IS NULL "
            "AND reviewed_at IS NULL) OR "
            "(review_status IN ('accepted', 'rejected') "
            "AND reviewer_membership_id IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_ticket_suggestions_review",
        ),
        Index(
            "ix_ticket_suggestions_ticket_chronology",
            "organization_id",
            "ticket_id",
            "created_at",
            "suggestion_id",
        ),
    )
