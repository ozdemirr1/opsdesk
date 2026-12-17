from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from tests.integration.test_ticket_constraints import (
    persist,
    seed_ticket_context,
    ticket_insert,
)

from opsdesk.db.models import TicketRow, TicketSuggestionRow
from opsdesk.db.session import session_scope

pytestmark = pytest.mark.integration
SUGGESTIONS = TicketSuggestionRow.__table__


@pytest.fixture
def context(identity_scope):
    with identity_scope() as factory:
        ids = seed_ticket_context(factory)
        ticket_id = persist(factory, ticket_insert(ids))
        values = dict(
            organization_id=ids["organization_id"],
            ticket_id=ticket_id,
            job_id=uuid4(),
            summary="The Open view is empty.",
            category="ticket_management",
            suggested_priority="urgent",
            original_priority="medium",
            reason="Synthetic classification for a storage test.",
            needs_human_review=False,
            model="test-model",
            prompt_version="v1",
            duration_ms=120,
        )
        yield factory, ids, values


def insert(factory, values):
    return persist(
        factory,
        SUGGESTIONS.insert().values(**values).returning(SUGGESTIONS.c.suggestion_id),
    )


def assert_rejected(factory, values, code, constraint):
    with pytest.raises(IntegrityError) as error:
        insert(factory, values)
    assert error.value.orig.sqlstate == code
    assert error.value.orig.diag.constraint_name == constraint


def test_pending_defaults_and_distinct_jobs_on_one_ticket(context):
    factory, _, values = context
    first = insert(factory, values)
    assert_rejected(factory, values, "23505", "uq_ticket_suggestions_job")
    second = insert(
        factory, dict(values, job_id=uuid4(), input_tokens=0, output_tokens=0)
    )
    with session_scope(factory) as session:
        row = session.get(TicketSuggestionRow, first)
        assert row.review_status == "pending"
        assert row.needs_human_review is False
        assert row.reviewed_at is row.reviewer_membership_id is None
        assert row.created_at.tzinfo is not None
        assert row.input_tokens is row.output_tokens is None
        measured = session.get(TicketSuggestionRow, second)
        assert measured.input_tokens == measured.output_tokens == 0
        assert (
            session.get(TicketRow, row.ticket_id).priority
            == row.original_priority
            == "medium"
        )
        assert row.suggested_priority == "urgent"


def test_rejects_mismatched_ticket_and_reviewer(context):
    factory, ids, values = context
    assert_rejected(
        factory,
        dict(values, organization_id=ids["foreign_organization_id"]),
        "23503",
        "fk_ticket_suggestions_ticket",
    )
    assert_rejected(
        factory,
        dict(
            values,
            review_status="accepted",
            reviewer_membership_id=ids["foreign_membership_id"],
            reviewed_at=datetime.now(UTC),
        ),
        "23503",
        "fk_ticket_suggestions_reviewer",
    )
    with session_scope(factory) as session:
        assert session.scalar(select(TicketSuggestionRow.suggestion_id)) is None


@pytest.mark.parametrize("status", ["pending", "accepted", "rejected"])
@pytest.mark.parametrize("has_reviewer", [False, True])
@pytest.mark.parametrize("has_time", [False, True])
def test_review_requires_matching_metadata(context, status, has_reviewer, has_time):
    factory, ids, values = context
    values.update(
        review_status=status,
        reviewer_membership_id=ids["creator_membership_id"] if has_reviewer else None,
        reviewed_at=datetime.now(UTC) if has_time else None,
    )
    needs_decision = status in ("accepted", "rejected")
    if has_reviewer == has_time == needs_decision:
        assert insert(factory, values) > 0
    else:
        assert_rejected(factory, values, "23514", "ck_ticket_suggestions_review")


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("summary", "s" * 501),
        ("summary", "   "),
        ("reason", "r" * 301),
        ("reason", "\t"),
        ("category", "ticket_filtering"),
        ("suggested_priority", "super_urgent"),
        ("original_priority", "critical"),
        ("model", ""),
        ("prompt_version", " "),
        ("input_tokens", -1),
        ("output_tokens", -1),
        ("duration_ms", -1),
        ("review_status", "finished"),
    ],
)
def test_database_checks_direct_writes(context, field, bad_value):
    factory, _, values = context
    constraint = "review" if field == "review_status" else field
    assert_rejected(
        factory,
        {**values, field: bad_value},
        "23514",
        f"ck_ticket_suggestions_{constraint}",
    )


def test_migrated_columns_and_scope_index(integration_engine):
    with integration_engine.connect() as connection:
        inspector = inspect(connection)
        columns = {c["name"]: c for c in inspector.get_columns("ticket_suggestions")}
        assert set(columns) == set(SUGGESTIONS.c.keys())
        assert {name for name, column in columns.items() if column["nullable"]} == {
            "reviewer_membership_id",
            "reviewed_at",
            "input_tokens",
            "output_tokens",
        }
        assert columns["suggestion_id"]["identity"]["always"]
        assert columns["reviewed_at"]["type"].timezone
        indexes = {
            i["name"]: i["column_names"]
            for i in inspector.get_indexes("ticket_suggestions")
        }
        assert indexes["ix_ticket_suggestions_ticket_chronology"] == [
            "organization_id",
            "ticket_id",
            "created_at",
            "suggestion_id",
        ]
