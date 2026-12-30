"""Durable analysis requests and the separate intent to publish each job."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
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


class AnalysisJobRow(Base):
    __tablename__ = "analysis_jobs"

    job_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    organization_id: Mapped[int] = mapped_column(BigInteger)
    ticket_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    requested_by_membership_id: Mapped[int] = mapped_column(BigInteger)
    idempotency_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'queued'"))
    error_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("statement_timestamp()")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("statement_timestamp()"),
        onupdate=text("statement_timestamp()"),
    )

    __table_args__ = (
        PrimaryKeyConstraint("job_id", name="pk_analysis_jobs"),
        UniqueConstraint(
            "organization_id",
            "user_id",
            "idempotency_key",
            name="uq_analysis_jobs_org_user_idempotency_key",
        ),
        UniqueConstraint("organization_id", "job_id", name="uq_analysis_jobs_org_job"),
        ForeignKeyConstraint(
            ["organization_id", "ticket_id"],
            ["tickets.organization_id", "tickets.ticket_id"],
            name="fk_analysis_jobs_ticket",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "requested_by_membership_id", "user_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.membership_id",
                "organization_memberships.user_id",
            ],
            name="fk_analysis_jobs_requester_membership",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "char_length(idempotency_key) BETWEEN 1 AND 128 "
            "AND idempotency_key !~ '[^[:graph:]]'",
            name="ck_analysis_jobs_idempotency_key",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_analysis_jobs_status",
        ),
        CheckConstraint(
            "(status = 'queued' AND started_at IS NULL AND completed_at IS NULL AND error_code IS NULL) OR "
            "(status = 'running' AND started_at IS NOT NULL AND completed_at IS NULL AND error_code IS NULL) OR "
            "(status = 'completed' AND started_at IS NOT NULL AND completed_at IS NOT NULL AND error_code IS NULL) OR "
            "(status = 'failed' AND completed_at IS NOT NULL AND error_code IS NOT NULL)",
            name="ck_analysis_jobs_lifecycle",
        ),
        CheckConstraint(
            "(started_at IS NULL OR started_at >= created_at) AND "
            "(completed_at IS NULL OR completed_at >= coalesce(started_at, created_at))",
            name="ck_analysis_jobs_chronology",
        ),
        CheckConstraint(
            "error_code IS NULL OR error_code IN ("
            "'dispatch_failed', 'access_denied', 'ticket_unavailable', 'stale_ticket', "
            "'suggestion_refused', 'suggestion_incomplete', 'suggestion_invalid', "
            "'token_limit', 'provider_error', 'outcome_unknown', 'internal_error')",
            name="ck_analysis_jobs_error_code",
        ),
        Index("ix_analysis_jobs_org_created", "organization_id", "created_at"),
        Index(
            "ix_analysis_jobs_org_user_created",
            "organization_id",
            "user_id",
            "created_at",
        ),
    )


class AnalysisOutboxRow(Base):
    __tablename__ = "analysis_outbox"

    outbox_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    organization_id: Mapped[int] = mapped_column(BigInteger)
    job_id: Mapped[UUID] = mapped_column(Uuid)
    dispatch_state: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    claim_token: Mapped[UUID | None] = mapped_column(Uuid)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("statement_timestamp()")
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("statement_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("statement_timestamp()"),
        onupdate=text("statement_timestamp()"),
    )

    __table_args__ = (
        PrimaryKeyConstraint("outbox_id", name="pk_analysis_outbox"),
        UniqueConstraint("job_id", name="uq_analysis_outbox_job"),
        ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["analysis_jobs.organization_id", "analysis_jobs.job_id"],
            name="fk_analysis_outbox_job",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "dispatch_state IN ('pending', 'claimed', 'published', 'failed')",
            name="ck_analysis_outbox_state",
        ),
        CheckConstraint(
            "(dispatch_state = 'pending' AND attempts BETWEEN 0 AND 2) OR "
            "(dispatch_state <> 'pending' AND attempts BETWEEN 1 AND 3)",
            name="ck_analysis_outbox_attempts",
        ),
        CheckConstraint(
            "(dispatch_state = 'claimed' AND claim_token IS NOT NULL AND lease_until IS NOT NULL) OR "
            "(dispatch_state <> 'claimed' AND claim_token IS NULL AND lease_until IS NULL)",
            name="ck_analysis_outbox_claim",
        ),
        CheckConstraint(
            "(dispatch_state = 'published') = (published_at IS NOT NULL) "
            "AND (published_at IS NULL OR published_at >= created_at)",
            name="ck_analysis_outbox_publication",
        ),
        CheckConstraint(
            "(last_error_code IS NULL OR last_error_code IN ('broker_unavailable', 'publish_error', 'lease_expired')) "
            "AND (dispatch_state <> 'failed' OR last_error_code IS NOT NULL) "
            "AND (dispatch_state <> 'published' OR last_error_code IS NULL)",
            name="ck_analysis_outbox_error",
        ),
        Index("ix_analysis_outbox_due", "dispatch_state", "next_attempt_at"),
        Index("ix_analysis_outbox_lease", "dispatch_state", "lease_until"),
    )
