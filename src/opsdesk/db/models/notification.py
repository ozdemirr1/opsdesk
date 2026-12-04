"""Persistent logical events and completed simulation outcomes."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.db.base import Base


class NotificationEventRow(Base):
    __tablename__ = "notification_events"
    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ticket_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("statement_timestamp()"),
        nullable=False,
    )
    dispatch_state: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    replay_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("statement_timestamp()"),
    )
    claim_token: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        CheckConstraint(
            "dispatch_state IN ('pending', 'claimed', 'published', 'failed')",
            name="ck_notification_dispatch_state",
        ),
        CheckConstraint(
            "attempts BETWEEN 0 AND 3 AND total_attempts >= attempts AND replay_count >= 0",
            name="ck_notification_dispatch_attempts",
        ),
        CheckConstraint(
            "(dispatch_state = 'claimed' AND claim_token IS NOT NULL AND lease_until IS NOT NULL) OR (dispatch_state <> 'claimed' AND claim_token IS NULL AND lease_until IS NULL)",
            name="ck_notification_dispatch_claim",
        ),
        CheckConstraint(
            "(dispatch_state = 'published' AND published_at IS NOT NULL) OR (dispatch_state <> 'published' AND published_at IS NULL)",
            name="ck_notification_dispatch_publication",
        ),
        CheckConstraint(
            "dispatch_state <> 'pending' OR attempts < 3",
            name="ck_notification_dispatch_pending_budget",
        ),
        CheckConstraint(
            "last_error_code IS NULL OR last_error_code IN ('broker_unavailable', 'publish_error', 'lease_expired')",
            name="ck_notification_dispatch_error",
        ),
        Index("ix_notification_dispatch_due", "dispatch_state", "next_attempt_at"),
        Index("ix_notification_dispatch_lease", "dispatch_state", "lease_until"),
        ForeignKeyConstraint(
            ["organization_id", "ticket_id"],
            ["tickets.organization_id", "tickets.ticket_id"],
            name="fk_notification_events_ticket",
            ondelete="RESTRICT",
        ),
    )


class NotificationResultRow(Base):
    __tablename__ = "notification_results"
    event_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "notification_events.event_id",
            name="fk_notification_results_event",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("statement_timestamp()"),
        nullable=False,
    )
