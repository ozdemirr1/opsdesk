from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from opsdesk.db.models import (
    NotificationEventRow,
    NotificationResultRow,
    OrganizationMembershipRow,
    OrganizationRow,
    TicketRow,
    UserRow,
)

# Dispatcher tests use separate committed sessions and the same guarded scope.
from opsdesk.db.repositories.notification_dispatch import (
    NotificationDispatchStore,
    ReplayRejected,
)
from opsdesk.jobs.dispatch import ExhaustedClaim, TemporaryPublishError, dispatch_batch
from opsdesk.jobs.notifications import (
    UnknownNotificationEvent,
    process_notification,
    record_simulation,
)

pytestmark = pytest.mark.integration


def seed(factory):
    with factory.begin() as session:
        user = UserRow(email=f"{uuid4()}@example.com", password_hash="synthetic-hash")
        org = OrganizationRow(name="Notification test")
        session.add_all([user, org])
        session.flush()
        member = OrganizationMembershipRow(
            user_id=user.user_id, organization_id=org.organization_id, role="owner"
        )
        session.add(member)
        session.flush()
        ticket = TicketRow(
            organization_id=org.organization_id,
            requester_membership_id=member.membership_id,
            creator_membership_id=member.membership_id,
            title="Synthetic",
            description="No real email",
        )
        session.add(ticket)
        session.flush()
        event = NotificationEventRow(
            event_id=uuid4(),
            organization_id=org.organization_id,
            ticket_id=ticket.ticket_id,
        )
        session.add(event)
        return event.event_id, org.organization_id, ticket.ticket_id


def count(factory):
    with factory() as session:
        return session.scalar(select(func.count()).select_from(NotificationResultRow))


def test_sequential_redelivery_and_new_session(identity_scope):
    with identity_scope() as factory:
        event, _, _ = seed(factory)
        assert process_notification(factory, event) is True
        with factory() as session:
            completed = session.get(NotificationResultRow, event).completed_at
        # A fresh session has no in-memory deduplication history.
        assert process_notification(factory, event) is False
        with factory() as session:
            assert session.get(NotificationResultRow, event).completed_at == completed
        assert count(factory) == 1


def test_concurrent_delivery_creates_one_result(identity_scope):
    with identity_scope() as factory:
        event, _, _ = seed(factory)
        barrier = Barrier(8)

        def run(_):
            barrier.wait(timeout=10)
            return process_notification(factory, event)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(run, range(8)))
        assert results.count(True) == 1
        assert results.count(False) == 7
        assert count(factory) == 1


def test_separate_events_and_organizations_remain_independent(identity_scope):
    with identity_scope() as factory:
        first, org, ticket = seed(factory)
        second = uuid4()
        with factory.begin() as session:
            session.add(
                NotificationEventRow(
                    event_id=second, organization_id=org, ticket_id=ticket
                )
            )
        foreign, _, _ = seed(factory)
        assert all(
            process_notification(factory, event) for event in [first, second, foreign]
        )
        assert count(factory) == 3
        assert process_notification(factory, first) is False
        assert count(factory) == 3


def test_rollback_does_not_leave_completion(identity_scope):
    with identity_scope() as factory:
        event, _, _ = seed(factory)
        with pytest.raises(RuntimeError, match="injected"):
            with factory.begin() as session:
                assert record_simulation(session, event)
                raise RuntimeError("injected before commit")
        assert count(factory) == 0
        assert process_notification(factory, event)
        assert count(factory) == 1


def test_unknown_event_has_no_result(identity_scope):
    with identity_scope() as factory:
        with pytest.raises(UnknownNotificationEvent):
            process_notification(factory, uuid4())
        assert count(factory) == 0


def test_cross_tenant_event_and_reused_identity_rejected(identity_scope):
    with identity_scope() as factory:
        event, org, ticket = seed(factory)
        _, foreign_org, foreign_ticket = seed(factory)
        for identity, organization, target in [
            (uuid4(), foreign_org, ticket),
            (event, foreign_org, foreign_ticket),
        ]:
            with pytest.raises(IntegrityError):
                with factory.begin() as session:
                    session.add(
                        NotificationEventRow(
                            event_id=identity,
                            organization_id=organization,
                            ticket_id=target,
                        )
                    )
        with factory() as session:
            row = session.get(NotificationEventRow, event)
            assert (row.organization_id, row.ticket_id) == (org, ticket)
        assert count(factory) == 0


def test_database_rejects_duplicate_and_orphan_results(identity_scope):
    with identity_scope() as factory:
        event, _, _ = seed(factory)
        assert process_notification(factory, event)
        for identity in [event, uuid4()]:
            with pytest.raises(IntegrityError):
                with factory.begin() as session:
                    session.add(NotificationResultRow(event_id=identity))
        assert count(factory) == 1


def expire_claim(factory, event):
    with factory.begin() as session:
        session.execute(
            update(NotificationEventRow)
            .where(NotificationEventRow.event_id == event)
            .values(lease_until=func.clock_timestamp() - text("interval '1 second'"))
        )


def make_due(factory, event):
    with factory.begin() as session:
        session.execute(
            update(NotificationEventRow)
            .where(NotificationEventRow.event_id == event)
            .values(
                next_attempt_at=func.clock_timestamp() - text("interval '1 second'")
            )
        )


def test_concurrent_claims_do_not_share_event(identity_scope):
    with identity_scope() as factory:
        events = {seed(factory)[0] for _ in range(8)}
        store = NotificationDispatchStore(factory)
        barrier = Barrier(8)

        def take(_):
            barrier.wait(timeout=10)
            return store.claim_next()

        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(take, range(8)))
        assert {claim.event_id for claim in claims} == events
        assert len({claim.token for claim in claims}) == 8
        assert all(claim.attempt == 1 for claim in claims)
        assert store.claim_next() is None


def test_locked_candidate_is_skipped(identity_scope):
    with identity_scope() as factory:
        first = seed(factory)[0]
        second = seed(factory)[0]
        with factory.begin() as blocker:
            blocker.scalar(
                select(NotificationEventRow)
                .where(NotificationEventRow.event_id == first)
                .with_for_update()
            )
            claim = NotificationDispatchStore(factory).claim_next()
            assert claim.event_id == second


def test_expired_claim_and_old_token_cannot_overwrite_new_claim(identity_scope):
    with identity_scope() as factory:
        event = seed(factory)[0]
        store = NotificationDispatchStore(factory)
        old = store.claim_next()
        expire_claim(factory, event)
        assert store.finish(old) == "lost"
        current = store.claim_next()
        assert current.event_id == event and current.token != old.token
        assert current.attempt == 2
        assert store.finish(old, error_code="broker_unavailable") == "lost"
        assert store.finish(current) == "published"
        assert store.finish(old) == "lost"
        assert store.status(event)["state"] == "published"
        assert not store.status(event)["completed"]


def test_outage_backoff_exhaustion_and_explicit_replay(identity_scope):
    with identity_scope() as factory:
        event = seed(factory)[0]
        store = NotificationDispatchStore(factory)

        def unavailable(_):
            # Broker IO observes a committed claim, without its row lock held.
            with factory.begin() as observer:
                row = observer.scalar(
                    select(NotificationEventRow)
                    .where(NotificationEventRow.event_id == event)
                    .with_for_update(nowait=True)
                )
                assert row.dispatch_state == "claimed"
            raise TemporaryPublishError("synthetic outage")

        for attempt in range(1, 4):
            counts = dispatch_batch(store, unavailable)
            state = "pending" if attempt < 3 else "failed"
            assert counts[state] == 1
            status = store.status(event)
            assert status["attempts"] == status["total_attempts"] == attempt
            assert status["state"] == state
            assert store.claim_next() is None
            if attempt < 3:
                with factory() as session:
                    seconds = session.scalar(
                        select(
                            func.extract(
                                "epoch",
                                NotificationEventRow.next_attempt_at
                                - func.clock_timestamp(),
                            )
                        ).where(NotificationEventRow.event_id == event)
                    )
                    assert 0 < seconds <= 5 * attempt
                make_due(factory, event)
        assert [row["event_id"] for row in store.list_failed()] == [str(event)]
        store.replay(event, expected_replay_count=0)
        assert store.list_failed() == []
        status = store.status(event)
        assert (
            status["attempts"],
            status["total_attempts"],
            status["replay_count"],
        ) == (0, 3, 1)
        sent = []
        assert dispatch_batch(store, sent.append)["published"] == 1
        assert sent == [event]
        assert store.status(event)["total_attempts"] == 4
        with pytest.raises(ReplayRejected):
            store.replay(event, expected_replay_count=0)
        store.replay(event, expected_replay_count=1)
        assert store.status(event)["replay_count"] == 2


def test_repeated_claim_crashes_exhaust_budget(identity_scope):
    with identity_scope() as factory:
        event = seed(factory)[0]
        store = NotificationDispatchStore(factory)
        for attempt in range(1, 4):
            assert store.claim_next().attempt == attempt
            expire_claim(factory, event)
        assert isinstance(store.claim_next(), ExhaustedClaim)
        assert store.status(event)["last_error_code"] == "lease_expired"
        assert store.status(event)["state"] == "failed"
        assert store.claim_next() is None


def test_publish_record_gap_and_completion_are_independent(identity_scope):
    with identity_scope() as factory:
        event = seed(factory)[0]
        store = NotificationDispatchStore(factory)
        messages = []
        first = store.claim_next()
        messages.append(first.event_id)
        # Crash after acceptance: no finish call. Lease recovery republishes.
        expire_claim(factory, event)
        assert dispatch_batch(store, messages.append)["published"] == 1
        assert messages == [event, event]
        assert store.status(event)["completed"] is False
        assert [process_notification(factory, item) for item in messages] == [
            True,
            False,
        ]
        assert count(factory) == 1
        assert store.status(event)["completed"] is True
        with pytest.raises(ReplayRejected):
            store.replay(event, expected_replay_count=0)


@pytest.mark.parametrize("mode", ["missing", "pending", "claimed"])
def test_replay_rejects_ineligible_work(identity_scope, mode):
    with identity_scope() as factory:
        event = seed(factory)[0] if mode != "missing" else uuid4()
        store = NotificationDispatchStore(factory)
        if mode == "claimed":
            store.claim_next()
        with pytest.raises(ReplayRejected):
            store.replay(event, expected_replay_count=0)


def test_dispatch_batch_stops_at_ten(identity_scope):
    with identity_scope() as factory:
        events = {seed(factory)[0] for _ in range(12)}
        sent = []
        store = NotificationDispatchStore(factory)
        assert dispatch_batch(store, sent.append)["published"] == 10
        assert len(sent) == len(set(sent)) == 10
        assert set(sent) < events
        assert sum(store.status(e)["state"] == "pending" for e in events) == 2


@pytest.mark.parametrize(
    "values",
    [
        {"dispatch_state": "unknown"},
        {"attempts": 4, "total_attempts": 4},
        {"dispatch_state": "claimed"},
        {"dispatch_state": "published"},
        {"claim_token": uuid4()},
        {"last_error_code": "raw-secret"},
    ],
)
def test_invalid_dispatch_state_rejected_by_database(identity_scope, values):
    with identity_scope() as factory:
        event = seed(factory)[0]
        with pytest.raises(IntegrityError):
            with factory.begin() as session:
                session.execute(
                    update(NotificationEventRow)
                    .where(NotificationEventRow.event_id == event)
                    .values(**values)
                )
        assert NotificationDispatchStore(factory).status(event)["state"] == "pending"
