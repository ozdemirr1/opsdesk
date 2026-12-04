"""Short PostgreSQL claims; broker IO never runs under these row locks."""

from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, text, update

from opsdesk.db.models import NotificationEventRow as Event
from opsdesk.db.models import NotificationResultRow as Result
from opsdesk.jobs.dispatch import (
    LEASE_SECONDS,
    MAX_ATTEMPTS,
    DispatchClaim,
    ExhaustedClaim,
)


class ReplayRejected(ValueError):
    pass


class NotificationDispatchStore:
    def __init__(self, factory):
        self.factory = factory

    @staticmethod
    def _bound(session):
        session.execute(text("SET LOCAL lock_timeout = '2s'"))
        session.execute(text("SET LOCAL statement_timeout = '3s'"))

    def claim_next(self) -> DispatchClaim | ExhaustedClaim | None:
        with self.factory.begin() as session:
            self._bound(session)
            now = session.scalar(select(func.clock_timestamp()))
            row = session.scalar(
                select(Event)
                .where(
                    or_(
                        and_(
                            Event.dispatch_state == "pending",
                            Event.next_attempt_at <= now,
                        ),
                        and_(
                            Event.dispatch_state == "claimed", Event.lease_until <= now
                        ),
                    )
                )
                .order_by(Event.next_attempt_at, Event.created_at, Event.event_id)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if row is None:
                return None
            if row.attempts >= MAX_ATTEMPTS:
                row.dispatch_state = "failed"
                row.claim_token = None
                row.lease_until = None
                row.last_error_code = "lease_expired"
                return ExhaustedClaim(row.event_id)
            token = uuid4()
            if row.dispatch_state == "claimed":
                row.last_error_code = "lease_expired"
            row.dispatch_state = "claimed"
            row.attempts += 1
            row.total_attempts += 1
            row.claim_token = token
            row.lease_until = now + timedelta(seconds=LEASE_SECONDS)
            return DispatchClaim(row.event_id, token, row.attempts)

    def finish(self, claim: DispatchClaim, *, error_code=None, retryable=True) -> str:
        if error_code not in (None, "broker_unavailable", "publish_error"):
            raise ValueError("Unsupported dispatch error code")
        state = (
            "published"
            if error_code is None
            else ("pending" if retryable and claim.attempt < MAX_ATTEMPTS else "failed")
        )
        values = dict(
            dispatch_state=state,
            claim_token=None,
            lease_until=None,
            last_error_code=error_code,
            published_at=func.clock_timestamp() if state == "published" else None,
        )
        if state == "pending":
            values["next_attempt_at"] = func.clock_timestamp() + timedelta(
                seconds=5 * claim.attempt
            )
        with self.factory.begin() as session:
            self._bound(session)
            changed = session.execute(
                update(Event)
                .where(
                    Event.event_id == claim.event_id,
                    Event.dispatch_state == "claimed",
                    Event.claim_token == claim.token,
                    Event.attempts == claim.attempt,
                    Event.lease_until > func.clock_timestamp(),
                )
                .values(**values)
                .returning(Event.event_id)
            ).scalar_one_or_none()
        return state if changed is not None else "lost"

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
