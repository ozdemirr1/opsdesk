"""Exercise both worker transactions against the guarded PostgreSQL database."""

from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from tests.integration import test_comments
from tests.integration.test_analysis_api import headers, path
from tests.integration.test_ticket_creation import build_app
from tests.integration.test_ticket_priority import setup_role

from opsdesk.db.models import (
    AnalysisJobRow,
    AnalysisOutboxRow,
    OrganizationMembershipRow,
    OrganizationRow,
    TicketRow,
    TicketSuggestionRow,
    UserRow,
)
from opsdesk.db.repositories.analysis_dispatch import AnalysisDispatchStore
from opsdesk.db.repositories.ticket_suggestions import (
    SqlAlchemyTicketSuggestionRepository,
)
from opsdesk.jobs.analysis import AnalysisOutput, process_analysis
from opsdesk.jobs.dispatch import (
    PermanentPublishError,
    TemporaryPublishError,
    dispatch_batch,
)
from opsdesk.tickets.suggestion import (
    SuggestionIncomplete,
    SuggestionRefused,
    SuggestionTokenLimitExceeded,
    TicketSuggestion,
)

pytestmark = pytest.mark.integration
context = test_comments.context


@pytest.fixture
def queued(context):
    factory, data = context
    setup_role(factory, data)
    with TestClient(build_app(factory)) as client:
        response = client.post(path(data), headers=headers(data))
        assert response.status_code == 202
    return factory, data, UUID(response.json()["job_id"])


def proposal():
    return AnalysisOutput(
        TicketSuggestion(
            summary="Issue",
            category="ticket_management",
            priority="high",
            reason="Simulated priority",
            needs_human_review=True,
        ),
        "fake-v1",
    )


def assert_failure(factory, job_id, code, *, started):
    with factory() as reader:
        job = reader.get(AnalysisJobRow, job_id)
        assert (job.status, job.error_code) == ("failed", code)
        assert (job.started_at is not None) == started
        assert job.completed_at is not None
        assert reader.scalar(select(TicketSuggestionRow)) is None
        assert reader.get(TicketRow, job.ticket_id).priority == "medium"


@pytest.mark.parametrize(
    "model,ids,field,value,code",
    [
        (OrganizationMembershipRow, "members", "is_active", False, "access_denied"),
        (OrganizationMembershipRow, "members", "role", "customer", "access_denied"),
        (UserRow, "users", "is_active", False, "access_denied"),
        (OrganizationRow, "orgs", "is_active", False, "access_denied"),
        (TicketRow, "tickets", "status", "closed", "ticket_unavailable"),
    ],
)
@pytest.mark.parametrize("timing", ["queued", "during_call"])
def test_access_change(queued, model, ids, field, value, code, timing):
    factory, data, job_id = queued
    calls = []
    observed = []

    def change():
        with factory.begin() as writer:
            lock = {"nowait": True}
            job = writer.get(AnalysisJobRow, job_id, with_for_update=lock)
            row = writer.get(model, data[ids][0], with_for_update=lock)
            observed.append(job.status)
            setattr(row, field, value)

    def provider(ticket_text):
        calls.append(ticket_text)
        change()
        return proposal()

    if timing == "queued":
        change()
    assert process_analysis(factory, job_id, provider) == code
    during_call = timing == "during_call"
    assert observed == ["running" if during_call else "queued"]
    assert calls == (
        ["Title: Synthetic issue\nDescription: Synthetic details"]
        if during_call
        else []
    )
    assert_failure(factory, job_id, code, started=during_call)


@pytest.mark.parametrize("field", ["title", "description", "updated_at"])
def test_changed_snapshot_is_discarded(queued, field):
    factory, data, job_id = queued

    def provider(_):
        with factory.begin() as session:
            row = session.get(
                TicketRow, data["tickets"][0], with_for_update={"nowait": True}
            )
            setattr(
                row,
                field,
                func.clock_timestamp() if field == "updated_at" else "Edited",
            )
        return proposal()

    assert process_analysis(factory, job_id, provider) == "stale_ticket"
    assert_failure(factory, job_id, "stale_ticket", started=True)


@pytest.mark.parametrize(
    "error,code",
    [
        (SuggestionRefused, "suggestion_refused"),
        (SuggestionIncomplete, "suggestion_incomplete"),
        (SuggestionTokenLimitExceeded, "token_limit"),
        (TimeoutError, "outcome_unknown"),
        (RuntimeError, "provider_error"),
        (None, "suggestion_invalid"),
    ],
)
def test_provider_outcome(queued, error, code):
    factory, _, job_id = queued
    calls = []

    def provider(_):
        calls.append(job_id)
        if error:
            raise error()
        output = proposal()
        output.suggestion.priority = "invalid"
        return output

    assert process_analysis(factory, job_id, provider) == code
    assert calls == [job_id]
    assert_failure(factory, job_id, code, started=True)


def test_failure_after_flush_rolls_back_proposal(queued, monkeypatch):
    factory, _, job_id = queued
    repo = SqlAlchemyTicketSuggestionRepository
    insert = repo.add_pending
    flushed = []

    def fail(self, **kwargs):
        flushed.append(insert(self, **kwargs).job_id)
        raise RuntimeError("Synthetic failure")

    monkeypatch.setattr(repo, "add_pending", fail)
    with pytest.raises(RuntimeError, match="Analysis persistence failed"):
        process_analysis(factory, job_id, lambda _: proposal())
    assert flushed == [job_id]
    assert_failure(factory, job_id, "internal_error", started=True)


@pytest.mark.parametrize(
    "error,state",
    [(PermanentPublishError, "failed"), (TemporaryPublishError, "pending")],
)
def test_broker_failure(queued, error, state):
    factory, _, job_id = queued

    def publish(identity):
        assert identity == job_id
        raise error()

    assert dispatch_batch(AnalysisDispatchStore(factory), publish, limit=1)[state] == 1
    with factory() as session:
        assert session.scalar(select(AnalysisOutboxRow)).dispatch_state == state
        if state == "pending":
            assert session.get(AnalysisJobRow, job_id).status == "queued"
            return
    assert_failure(factory, job_id, "dispatch_failed", started=False)


@pytest.mark.parametrize("already_processed", [True, False])
def test_expired_final_claim_preserves_worker_result(queued, already_processed):
    factory, _, job_id = queued
    store = AnalysisDispatchStore(factory)
    assert store.claim_next().event_id == job_id
    if already_processed:
        assert process_analysis(factory, job_id, lambda _: proposal()) == "completed"
    with factory.begin() as session:
        row = session.scalar(select(AnalysisOutboxRow))
        row.attempts = 3
        row.lease_until = func.clock_timestamp() - timedelta(seconds=1)
    assert (
        dispatch_batch(store, lambda _: pytest.fail("Exhausted claim"))["failed"] == 1
    )
    with factory() as session:
        assert (
            session.scalar(select(AnalysisOutboxRow)).last_error_code == "lease_expired"
        )
        if already_processed:
            assert session.get(AnalysisJobRow, job_id).status == "completed"
            assert session.scalar(select(TicketSuggestionRow)).job_id == job_id
            return
    assert_failure(factory, job_id, "dispatch_failed", started=False)
