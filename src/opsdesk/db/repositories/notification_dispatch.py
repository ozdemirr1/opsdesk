"""Short PostgreSQL claims; broker IO never runs under these row locks."""

from uuid import UUID

from sqlalchemy import func, select

from opsdesk.db.models import NotificationEventRow as Event
from opsdesk.db.models import NotificationResultRow as Result
from opsdesk.db.repositories.dispatch import DispatchStore


class ReplayRejected(ValueError):
    pass


class NotificationDispatchStore(DispatchStore):
    model = Event
    key_name = "event_id"

    def on_claim(self, row):
        row.total_attempts += 1

    def status(self, event_id: UUID) -> dict:
        with self.factory.begin() as session:
            self._bound(session)
            row = session.get(Event, event_id)
            if row is None:
                raise ReplayRejected("Event does not exist")
            return dict(
                event_id=str(row.event_id),
                state=row.dispatch_state,
                attempts=row.attempts,
                total_attempts=row.total_attempts,
                replay_count=row.replay_count,
                last_error_code=row.last_error_code,
                next_attempt_at=row.next_attempt_at.isoformat(),
                lease_until=row.lease_until.isoformat() if row.lease_until else None,
                published_at=row.published_at.isoformat() if row.published_at else None,
                completed=session.get(Result, event_id) is not None,
            )

    def list_failed(self, *, limit: int = 10) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 10:
            raise ValueError("List limit must be between 1 and 10")
        with self.factory.begin() as session:
            self._bound(session)
            identities = session.scalars(
                select(Event.event_id)
                .where(Event.dispatch_state == "failed")
                .order_by(Event.created_at, Event.event_id)
                .limit(limit)
            ).all()
        return [self.status(identity) for identity in identities]

    def replay(self, event_id: UUID, *, expected_replay_count: int) -> None:
        if type(expected_replay_count) is not int or expected_replay_count < 0:
            raise ReplayRejected("Expected replay count must be nonnegative")
        with self.factory.begin() as session:
            self._bound(session)
            row = session.scalar(
                select(Event).where(Event.event_id == event_id).with_for_update()
            )
            if (
                row is None
                or row.dispatch_state not in ("failed", "published")
                or row.replay_count != expected_replay_count
                or session.get(Result, event_id) is not None
            ):
                raise ReplayRejected(
                    "Replay requires an incomplete failed/published event and matching replay count"
                )
            row.dispatch_state = "pending"
            row.attempts = 0
            row.replay_count += 1
            row.next_attempt_at = func.clock_timestamp()
            row.published_at = None
            row.claim_token = None
            row.lease_until = None
            row.last_error_code = None
