"""Persistent logical events and completed simulation outcomes."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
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
    __table_args__ = (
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
