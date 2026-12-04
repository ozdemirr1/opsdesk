"""One committed simulation result per persisted event; no external email."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from opsdesk.db.models import NotificationEventRow, NotificationResultRow, TicketRow


class UnknownNotificationEvent(ValueError):
    pass


def parse_event_id(value: str) -> UUID:
    if not isinstance(value, str):
        raise ValueError("A UUID event ID is required")
    try:
        return UUID(value)
    except ValueError:
        raise ValueError("A UUID event ID is required") from None


def record_simulation(session, event_id: UUID) -> bool:
    # Read trusted persisted data; never accept organization/Ticket IDs from a task.
    event = session.scalar(
        select(NotificationEventRow.event_id)
        .join(
            TicketRow,
            (TicketRow.organization_id == NotificationEventRow.organization_id)
            & (TicketRow.ticket_id == NotificationEventRow.ticket_id),
        )
        .where(NotificationEventRow.event_id == event_id)
    )
    if event is None:
        raise UnknownNotificationEvent("Notification event does not exist")
    result = session.execute(
        insert(NotificationResultRow)
        .values(event_id=event_id)
        .on_conflict_do_nothing(index_elements=[NotificationResultRow.event_id])
        .returning(NotificationResultRow.event_id)
    ).scalar_one_or_none()
    return result is not None


def process_notification(factory, event_id: UUID) -> bool:
    with factory.begin() as session:
        created = record_simulation(session, event_id)
    # Return only after commit, including the duplicate path.
    return created
