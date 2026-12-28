from uuid import uuid4

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.exc import IntegrityError
from tests.integration import test_comments
from tests.integration.test_ticket_priority import setup_role, value

from opsdesk.db.models import OrganizationMembershipRow, TicketSuggestionRow
from opsdesk.db.repositories.ticket_priority import SqlAlchemyTicketPriorityRepository
from opsdesk.db.repositories.ticket_suggestions import (
    SqlAlchemyTicketSuggestionRepository,
)
from opsdesk.db.repositories.tickets import SqlAlchemyTicketTransaction
from opsdesk.db.session import session_scope
from opsdesk.tickets.priority import TicketPriorityService
from opsdesk.tickets.services import (
    TicketNotFoundError,
    TicketOrganizationAccessDeniedError,
)
from opsdesk.tickets.suggestion import TicketSuggestion
from opsdesk.tickets.suggestion_service import (
    StaleSuggestionError,
    TicketSuggestionService,
)

context = test_comments.context
pytestmark = pytest.mark.integration
OUTPUT = TicketSuggestion(
    summary="All agents report errors assigning and replying to tickets.",
    category="ticket_management",
    priority="urgent",
    reason="All agents are blocked on both operations.",
    needs_human_review=False,
)
RUN = dict(
    suggestion=OUTPUT,
    model="test-model",
    prompt_version="v1",
    duration_ms=120,
    input_tokens=0,
)


def service(session):
    return TicketSuggestionService(
        SqlAlchemyTicketSuggestionRepository(session),
        SqlAlchemyTicketTransaction(session),
    )


def scope(data):
    return dict(
        actor_user_id=data["users"][0],
        organization_id=data["orgs"][0],
        ticket_id=data["tickets"][0],
    )


def jobs(factory):
    with session_scope(factory) as session:
        return list(session.scalars(select(TicketSuggestionRow.job_id)))


@pytest.mark.parametrize(
    "role,status", [("agent", "open"), ("admin", "in_progress"), ("owner", "open")]
)
def test_pending_round_trip_with_unchanged_ticket(context, role, status):
    factory, data = context
    setup_role(factory, data, role, status)
    before = value(factory, data)
    with session_scope(factory) as session:
        subject = service(session)
        snapshot = subject.prepare(**scope(data), job_id=uuid4())
        assert not session.in_transaction()
        saved = subject.save_pending(snapshot=snapshot, **RUN)
        assert not session.in_transaction()
    with session_scope(factory) as session:
        found = service(session).get_for_ticket(
            **scope(data), suggestion_id=saved.suggestion_id
        )
        assert found == saved
        assert found.job_id == snapshot.job_id
        assert found.original_priority == "medium"
        assert found.suggested_priority == "urgent"
        assert found.review_status == "pending"
        assert found.needs_human_review is False
        assert found.reviewed_at is found.reviewer_membership_id is None
        assert found.created_at.tzinfo is not None
        assert found.input_tokens == 0 and found.output_tokens is None
        assert (found.model, found.prompt_version, found.duration_ms) == (
            "test-model",
            "v1",
            120,
        )
    assert value(factory, data) == before


def test_staff_read_scope_and_revocation(context):
    factory, data = context
    setup_role(factory, data)
    with session_scope(factory) as session:
        subject = service(session)
        snapshot = subject.prepare(**scope(data), job_id=uuid4())
        saved = subject.save_pending(snapshot=snapshot, **RUN)
        args = dict(**scope(data), suggestion_id=saved.suggestion_id)
        for change in (
            dict(ticket_id=data["tickets"][1]),
            dict(organization_id=data["orgs"][1]),
            dict(actor_user_id=data["users"][2]),
            dict(suggestion_id=saved.suggestion_id + 1),
        ):
            assert subject.get_for_ticket(**(args | change)) is None
        with pytest.raises(TicketNotFoundError):
            subject.prepare(
                **(scope(data) | dict(ticket_id=data["tickets"][2])), job_id=uuid4()
            )
        setup_role(factory, data, "customer")
        assert subject.get_for_ticket(**args) is None
        setup_role(factory, data, "agent")
        with session_scope(factory) as other:
            other.execute(
                update(OrganizationMembershipRow)
                .where(OrganizationMembershipRow.membership_id == data["members"][0])
                .values(is_active=False)
            )
            other.commit()
        assert subject.get_for_ticket(**args) is None
        with pytest.raises(TicketOrganizationAccessDeniedError):
            subject.save_pending(snapshot=snapshot, **RUN)
    assert jobs(factory) == [snapshot.job_id]


@pytest.mark.parametrize("priorities", [("high",), ("high", "medium")])
def test_stale_analysis_preserves_intervening_changes(context, priorities):
    factory, data = context
    setup_role(factory, data)
    with session_scope(factory) as session:
        subject = service(session)
        snapshot = subject.prepare(**scope(data), job_id=uuid4())
        with session_scope(factory) as other:
            priority = TicketPriorityService(
                SqlAlchemyTicketPriorityRepository(other),
                SqlAlchemyTicketTransaction(other),
            )
            for new_priority in priorities:
                priority.change(**scope(data), priority=new_priority)
        with pytest.raises(StaleSuggestionError):
            subject.save_pending(snapshot=snapshot, **RUN)
        assert not session.in_transaction()
    assert jobs(factory) == []
    assert value(factory, data).priority == priorities[-1]


def test_failure_after_flush_rolls_back_before_session_close(context):
    factory, data = context
    setup_role(factory, data)
    before = value(factory, data)
    with session_scope(factory) as session:
        subject = service(session)
        snapshot = subject.prepare(**scope(data), job_id=uuid4())

        @event.listens_for(session, "before_commit", once=True)
        def fail_after_flush(active):
            with active.no_autoflush:
                assert (
                    active.scalar(select(TicketSuggestionRow.job_id)) == snapshot.job_id
                )
            raise RuntimeError("Injected failure after flush")

        with pytest.raises(RuntimeError, match="Injected failure"):
            subject.save_pending(snapshot=snapshot, **RUN)
        assert not session.in_transaction()
        assert jobs(factory) == []
        assert value(factory, data) == before


def test_duplicate_job_flush_error_keeps_first_result_and_session_usable(context):
    factory, data = context
    setup_role(factory, data)
    before = value(factory, data)
    with session_scope(factory) as session:
        subject = service(session)
        snapshot = subject.prepare(**scope(data), job_id=uuid4())
        saved = subject.save_pending(snapshot=snapshot, **RUN)
        with pytest.raises(IntegrityError) as exc:
            subject.save_pending(snapshot=snapshot, **RUN)
        assert exc.value.orig.sqlstate == "23505"
        assert exc.value.orig.diag.constraint_name == "uq_ticket_suggestions_job"
        assert not session.in_transaction()
        assert (
            subject.get_for_ticket(**scope(data), suggestion_id=saved.suggestion_id)
            == saved
        )
    assert jobs(factory) == [snapshot.job_id]
    assert value(factory, data) == before
