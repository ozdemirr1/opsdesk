from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from opsdesk.db.models import (
    NotificationEventRow,
    NotificationResultRow,
    OrganizationMembershipRow,
    OrganizationRow,
    TicketRow,
    UserRow,
)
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
