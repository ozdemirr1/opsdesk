from dataclasses import replace
from datetime import timedelta
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from tests.test_ticket_suggestion_service import ACTIVE, SCOPE, TICKET

from opsdesk.config import Settings
from opsdesk.tickets.analysis import (
    AnalysisBusyError,
    AnalysisConflictError,
    AnalysisJobRepository,
    AnalysisJobService,
    AnalysisQuotaError,
)
from opsdesk.tickets.priority import TicketPriorityContext
from opsdesk.tickets.repositories import TicketConcurrencyError, TicketTransaction
from opsdesk.tickets.services import TicketOrganizationAccessDeniedError

REQUEST = dict(SCOPE, idempotency_key="same-intent")


@pytest.fixture
def admission():
    repo = Mock(spec=AnalysisJobRepository)
    tx = Mock(spec=TicketTransaction)
    repo.lock_context.return_value = TicketPriorityContext(ACTIVE, TICKET)
    repo.find_by_idempotency_key.return_value = None
    repo.count_jobs.return_value = (4, 19)
    return AnalysisJobService(repo, tx, user_limit=5, org_limit=20), repo, tx


def test_last_slot_uses_current_membership(admission):
    service, repo, tx = admission
    job = service.request(**REQUEST)
    assert job is repo.create_job_with_outbox.return_value
    repo.count_jobs.assert_called_once_with(
        organization_id=10, user_id=42, window=timedelta(hours=1)
    )
    repo.create_job_with_outbox.assert_called_once_with(
        organization_id=10,
        ticket_id=20,
        user_id=42,
        requested_by_membership_id=ACTIVE.actor_membership.membership_id,
        idempotency_key="same-intent",
    )
    tx.commit.assert_called_once()
    tx.rollback.assert_not_called()


@pytest.mark.parametrize("counts", [(5, 19), (4, 20), (5, 20)])
def test_full_quota_rejects_only_new_keys(admission, counts):
    service, repo, tx = admission
    repo.count_jobs.return_value = counts
    with pytest.raises(AnalysisQuotaError):
        service.request(**REQUEST)
    repo.create_job_with_outbox.assert_not_called()
    tx.rollback.assert_called_once()
    tx.commit.assert_not_called()


def test_replay_requires_current_access_but_skips_new_job_checks(admission):
    service, repo, tx = admission
    repo.lock_context.return_value = None
    with pytest.raises(TicketOrganizationAccessDeniedError):
        service.request(**REQUEST)
    repo.find_by_idempotency_key.assert_not_called()
    repo.lock_context.return_value = TicketPriorityContext(
        ACTIVE, replace(TICKET, status="closed")
    )
    prior = Mock(ticket_id=20)
    repo.find_by_idempotency_key.return_value = prior
    assert service.request(**REQUEST) is prior
    repo.count_jobs.assert_not_called()
    repo.create_job_with_outbox.assert_not_called()
    tx.commit.assert_called_once()


@pytest.mark.parametrize(
    "target,error", [(20, None), (21, AnalysisConflictError), (None, AnalysisBusyError)]
)
def test_insert_conflict_reads_winner_in_same_transaction(admission, target, error):
    service, repo, tx = admission
    prior = Mock(ticket_id=target) if target else None
    repo.find_by_idempotency_key.side_effect = [None, prior]
    repo.create_job_with_outbox.return_value = None
    if error:
        with pytest.raises(error):
            service.request(**REQUEST)
        tx.rollback.assert_called_once()
        tx.commit.assert_not_called()
    else:
        assert service.request(**REQUEST) is prior
        tx.commit.assert_called_once()
    assert repo.find_by_idempotency_key.call_count == 2
    repo.create_job_with_outbox.assert_called_once()


@pytest.mark.parametrize(
    "failure,expected",
    [(TicketConcurrencyError, AnalysisBusyError), (RuntimeError, RuntimeError)],
)
def test_no_receipt_on_commit_failure(admission, failure, expected):
    service, repo, tx = admission
    tx.commit.side_effect = failure
    with pytest.raises(expected):
        service.request(**REQUEST)
    tx.rollback.assert_called_once()


def test_hourly_limits_from_environment(monkeypatch):
    monkeypatch.setenv("OPSDESK_ANALYSIS_USER_HOURLY_LIMIT", "7")
    monkeypatch.setenv("OPSDESK_ANALYSIS_ORG_HOURLY_LIMIT", "25")
    settings = Settings()
    assert (
        settings.analysis_user_hourly_limit,
        settings.analysis_org_hourly_limit,
    ) == (7, 25)
    monkeypatch.setenv("OPSDESK_ANALYSIS_ORG_HOURLY_LIMIT", "0")
    with pytest.raises(ValidationError):
        Settings()
