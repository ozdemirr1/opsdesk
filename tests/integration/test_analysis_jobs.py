"""Direct PostgreSQL guarantees, independent of HTTP and broker availability."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from tests.integration.test_ticket_constraints import (
    persist,
    seed_ticket_context,
    ticket_insert,
)

from opsdesk.db.models import (
    AnalysisJobRow,
    AnalysisOutboxRow,
    OrganizationMembershipRow,
    TicketRow,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def context(identity_scope):
    with identity_scope() as factory:
        ids = seed_ticket_context(factory)
        ticket_id = persist(factory, ticket_insert(ids))
        with factory() as session:
            member = session.get(
                OrganizationMembershipRow, ids["creator_membership_id"]
            )
            params = dict(
                organization_id=member.organization_id,
                user_id=member.user_id,
                requested_by_membership_id=member.membership_id,
                ticket_id=ticket_id,
                idempotency_key="request-1",
            )
        yield factory, ids, params


def job(params, **changes):
    return AnalysisJobRow(job_id=uuid4(), **(params | changes))


def intent(row, **changes):
    fields = dict(organization_id=row.organization_id, job_id=row.job_id)
    return AnalysisOutboxRow(outbox_id=uuid4(), **(fields | changes))


def rejected(factory, row, code, constraint):
    with pytest.raises(IntegrityError) as exc, factory.begin() as session:
        session.add(row)
        session.flush()
    assert exc.value.orig.sqlstate == code
    assert exc.value.orig.diag.constraint_name == constraint


def read_pair(factory, job_id):
    with factory() as reader:
        return (
            reader.get(AnalysisJobRow, job_id),
            reader.scalar(select(AnalysisOutboxRow).filter_by(job_id=job_id)),
        )


@pytest.mark.parametrize("commit", [False, True])
def test_job_and_outbox_visibility_across_sessions(context, commit):
    factory, _, params = context
    row = job(params)
    with factory() as writer:
        writer.add(row)
        writer.flush()
        outbox = intent(row)
        writer.add(outbox)
        writer.flush()
        assert writer.scalar(select(AnalysisOutboxRow.job_id)) == row.job_id
        assert read_pair(factory, row.job_id) == (None, None)
        if commit:
            writer.commit()
        else:
            writer.rollback()
    saved, event = read_pair(factory, row.job_id)
    if not commit:
        assert (saved, event) == (None, None)
        return
    assert saved.status == "queued"
    assert saved.started_at is saved.completed_at is saved.error_code is None
    assert event.dispatch_state == "pending" and event.attempts == 0
    assert event.outbox_id == outbox.outbox_id
    assert event.claim_token is event.lease_until is event.published_at is None
    assert event.organization_id == saved.organization_id
    assert saved.created_at.tzinfo and event.next_attempt_at.tzinfo
    rejected(factory, intent(row), "23505", "uq_analysis_outbox_job")


def test_wrong_outbox_organization_rolls_back_flushed_job(context):
    factory, ids, params = context
    row = job(params)
    with pytest.raises(IntegrityError) as exc, factory.begin() as writer:
        writer.add(row)
        writer.flush()
        writer.add(intent(row, organization_id=ids["foreign_organization_id"]))
        writer.flush()
    assert exc.value.orig.sqlstate == "23503"
    assert exc.value.orig.diag.constraint_name == "fk_analysis_outbox_job"
    assert read_pair(factory, row.job_id) == (None, None)


def test_request_key_scope_allows_fresh_analysis(context):
    factory, ids, params = context
    other_ticket = persist(factory, ticket_insert(ids))
    with factory.begin() as session:
        admin = session.get(OrganizationMembershipRow, ids["assignee_membership_id"])
        session.add_all(
            [
                job(params),
                job(params, idempotency_key="request-2"),
                job(
                    params,
                    user_id=admin.user_id,
                    requested_by_membership_id=admin.membership_id,
                ),
            ]
        )
    for ticket_id in (params["ticket_id"], other_ticket):
        rejected(
            factory,
            job(params, ticket_id=ticket_id),
            "23505",
            "uq_analysis_jobs_org_user_idempotency_key",
        )
    with factory() as reader:
        assert len(reader.scalars(select(AnalysisJobRow)).all()) == 3


def test_same_user_can_reuse_key_in_another_organization(context):
    factory, ids, params = context
    org = ids["foreign_organization_id"]
    with factory.begin() as session:
        session.add(job(params))
        member = OrganizationMembershipRow(
            organization_id=org, user_id=params["user_id"], role="agent"
        )
        session.add(member)
        session.flush()
        ticket_id = session.scalar(
            ticket_insert(
                ids,
                organization_id=org,
                requester_membership_id=ids["foreign_membership_id"],
                creator_membership_id=member.membership_id,
            )
        )
        session.add(
            job(
                params,
                organization_id=org,
                ticket_id=ticket_id,
                requested_by_membership_id=member.membership_id,
            )
        )
    with factory() as reader:
        assert set(reader.scalars(select(AnalysisJobRow.organization_id))) == {
            params["organization_id"],
            org,
        }


def test_membership_must_match_both_user_and_organization(context):
    factory, ids, params = context
    with factory.begin() as session:
        foreign = session.get(OrganizationMembershipRow, ids["foreign_membership_id"])
        ticket = TicketRow(
            organization_id=foreign.organization_id,
            requester_membership_id=foreign.membership_id,
            creator_membership_id=foreign.membership_id,
            title="Other ticket",
            description="Other organization",
        )
        session.add(ticket)
    rejected(
        factory,
        job(params, ticket_id=ticket.ticket_id),
        "23503",
        "fk_analysis_jobs_ticket",
    )
    for invalid in (
        job(params, requested_by_membership_id=ids["assignee_membership_id"]),
        job(
            params,
            requested_by_membership_id=foreign.membership_id,
            user_id=foreign.user_id,
        ),
    ):
        rejected(factory, invalid, "23503", "fk_analysis_jobs_requester_membership")


START = datetime(2026, 12, 29, tzinfo=UTC)
END = START + timedelta(seconds=5)


@pytest.mark.parametrize(
    ("fields", "constraint"),
    [
        (dict(idempotency_key=""), "idempotency_key"),
        (dict(idempotency_key="  "), "idempotency_key"),
        (dict(idempotency_key="a" * 129), "idempotency_key"),
        (dict(started_at=START), "lifecycle"),
        (dict(status="running"), "lifecycle"),
        (dict(status="completed", completed_at=END), "lifecycle"),
        (dict(status="failed", completed_at=END), "lifecycle"),
        (dict(status="failed", error_code="dispatch_failed"), "lifecycle"),
        (
            dict(status="failed", error_code="raw failure", completed_at=END),
            "error_code",
        ),
        (dict(status="completed", started_at=END, completed_at=START), "chronology"),
        (dict(status="running", started_at=START - timedelta(seconds=1)), "chronology"),
    ],
)
def test_invalid_job_metadata(context, fields, constraint):
    factory, _, params = context
    rejected(
        factory,
        job(params, created_at=START, **fields),
        "23514",
        "ck_analysis_jobs_" + constraint,
    )


def test_valid_job_and_dispatch_states(context):
    factory, _, params = context
    row = job(params, created_at=START)
    with factory.begin() as session:
        session.add(row)
        session.flush()
        event = intent(
            row,
            created_at=START,
            dispatch_state="claimed",
            attempts=1,
            claim_token=uuid4(),
            lease_until=END,
        )
        session.add(event)
        session.flush()
        event.dispatch_state = "published"
        event.published_at = START
        event.claim_token = event.lease_until = None
        row.status, row.started_at = "running", START
        session.flush()
        row.status, row.completed_at = "completed", END
        failed = job(
            params,
            idempotency_key="dispatch",
            created_at=START,
            status="failed",
            error_code="dispatch_failed",
            completed_at=END,
        )
        session.add(failed)
        session.flush()
        session.add(
            intent(
                failed,
                dispatch_state="failed",
                attempts=3,
                last_error_code="broker_unavailable",
            )
        )
    saved, published = read_pair(factory, row.job_id)
    assert saved.status == "completed" and published.dispatch_state == "published"
    failed_job, exhausted = read_pair(factory, failed.job_id)
    assert failed_job.started_at is None and failed_job.error_code == "dispatch_failed"
    assert exhausted.attempts == 3 and exhausted.dispatch_state == "failed"


@pytest.mark.parametrize(
    ("fields", "constraint"),
    [
        (dict(attempts=-1), "attempts"),
        (dict(attempts=3), "attempts"),
        (dict(dispatch_state="claimed", attempts=1, claim_token=uuid4()), "claim"),
        (dict(lease_until=END), "claim"),
        (dict(dispatch_state="published", attempts=1), "publication"),
        (dict(published_at=END), "publication"),
        (dict(dispatch_state="failed", attempts=1), "error"),
        (dict(last_error_code="raw error"), "error"),
    ],
)
def test_invalid_dispatch_metadata(context, fields, constraint):
    factory, _, params = context
    row = job(params)
    with factory.begin() as session:
        session.add(row)
    rejected(
        factory, intent(row, **fields), "23514", "ck_analysis_outbox_" + constraint
    )


def test_quota_and_dispatch_indexes(integration_engine):
    with integration_engine.connect() as connection:
        inspector = inspect(connection)
        indexes = {
            item["name"]: item["column_names"]
            for table in ("analysis_jobs", "analysis_outbox")
            for item in inspector.get_indexes(table)
        }
        assert indexes["ix_analysis_jobs_org_created"] == [
            "organization_id",
            "created_at",
        ]
        assert indexes["ix_analysis_jobs_org_user_created"] == [
            "organization_id",
            "user_id",
            "created_at",
        ]
        assert indexes["ix_analysis_outbox_due"] == [
            "dispatch_state",
            "next_attempt_at",
        ]
        assert indexes["ix_analysis_outbox_lease"] == ["dispatch_state", "lease_until"]
