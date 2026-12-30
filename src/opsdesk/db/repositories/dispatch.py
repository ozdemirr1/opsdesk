"""Shared PostgreSQL lease and publication protocol for both outboxes."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import and_, func, or_, select, text, update

from opsdesk.jobs.dispatch import (
    LEASE_SECONDS,
    MAX_ATTEMPTS,
    DispatchClaim,
    ExhaustedClaim,
)


class DispatchStore:
    """One lease per logical work ID. Subclasses supply the table and key."""

    model: type
    key_name: str

    def on_claim(self, row):
        pass

    def on_failure(self, session, identity):
        pass

    def __init__(self, factory):
        self.factory = factory

    @staticmethod
    def _bound(session):
        session.execute(text("SET LOCAL lock_timeout = '2s'"))
        session.execute(text("SET LOCAL statement_timeout = '3s'"))

    def claim_next(self) -> DispatchClaim | ExhaustedClaim | None:
        model = self.model
        key = getattr(model, self.key_name)
        with self.factory.begin() as session:
            self._bound(session)
            now = session.scalar(select(func.clock_timestamp()))
            row = session.scalar(
                select(model)
                .where(
                    or_(
                        and_(
                            model.dispatch_state == "pending",
                            model.next_attempt_at <= now,
                        ),
                        and_(
                            model.dispatch_state == "claimed", model.lease_until <= now
                        ),
                    )
                )
                .order_by(model.next_attempt_at, model.created_at, key)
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
                identity = getattr(row, self.key_name)
                self.on_failure(session, identity)
                return ExhaustedClaim(identity)
            token = uuid4()
            if row.dispatch_state == "claimed":
                row.last_error_code = "lease_expired"
            row.dispatch_state = "claimed"
            row.attempts += 1
            self.on_claim(row)
            row.claim_token = token
            row.lease_until = now + timedelta(seconds=LEASE_SECONDS)
            return DispatchClaim(getattr(row, self.key_name), token, row.attempts)

    def finish(self, claim: DispatchClaim, *, error_code=None, retryable=True) -> str:
        if error_code not in (None, "broker_unavailable", "publish_error"):
            raise ValueError("Unsupported dispatch error code")
        state = (
            "published"
            if error_code is None
            else ("pending" if retryable and claim.attempt < MAX_ATTEMPTS else "failed")
        )
        model = self.model
        key = getattr(model, self.key_name)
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
                update(model)
                .where(
                    key == claim.event_id,
                    model.dispatch_state == "claimed",
                    model.claim_token == claim.token,
                    model.attempts == claim.attempt,
                    model.lease_until > func.clock_timestamp(),
                )
                .values(**values)
                .returning(key)
            ).scalar_one_or_none()
            if changed is None:
                return "lost"
            if state == "failed":
                self.on_failure(session, changed)
            return state
