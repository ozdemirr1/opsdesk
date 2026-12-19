from dataclasses import replace
from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from tests.test_comment_service import ACCESS, TICKET

from opsdesk.tickets.priority import (
    PriorityPermissionError,
    PriorityStateError,
    TicketPriorityContext,
)
from opsdesk.tickets.repositories import TicketConcurrencyError, TicketTransaction
from opsdesk.tickets.services import (
    TicketActorUnavailableError,
    TicketNotFoundError,
    TicketOrganizationAccessDeniedError,
    TicketOrganizationSuspendedError,
)
from opsdesk.tickets.suggestion import TicketSuggestion
from opsdesk.tickets.suggestion_service import (
    StaleSuggestionError,
    SuggestionBusyError,
    TicketSuggestionRepository,
    TicketSuggestionService,
)

AGENT = replace(ACCESS.actor_membership, role="agent")
ACTIVE = replace(ACCESS, actor_membership=AGENT)
SCOPE = dict(actor_user_id=42, organization_id=10, ticket_id=20)
OUTPUT = TicketSuggestion(
    summary="An agent reports an empty filtered list.",
    category="ticket_management",
    priority="medium",
    reason="Clearing the filter restores the list.",
    needs_human_review=True,
)
RUN = dict(model="test-model", prompt_version="v1", duration_ms=120)


@pytest.fixture
def prepared():
    repo = Mock(spec=TicketSuggestionRepository)
    tx = Mock(spec=TicketTransaction)
    repo.lock_context.return_value = TicketPriorityContext(ACTIVE, TICKET)
    service = TicketSuggestionService(repo, tx)
    snapshot = service.prepare(**SCOPE, job_id=uuid4())
    tx.commit.assert_called_once()
    tx.reset_mock()
    repo.reset_mock()
    return service, repo, tx, snapshot


@pytest.mark.parametrize(
    "access,ticket,error",
    [
        (ACCESS, TICKET, PriorityPermissionError),
        (
            replace(ACTIVE, actor_user=replace(ACTIVE.actor_user, is_active=False)),
            TICKET,
            TicketActorUnavailableError,
        ),
        (
            replace(ACTIVE, actor_membership=replace(AGENT, is_active=False)),
            TICKET,
            TicketOrganizationAccessDeniedError,
        ),
        (
            replace(ACTIVE, organization=replace(ACTIVE.organization, is_active=False)),
            TICKET,
            TicketOrganizationSuspendedError,
        ),
        (ACTIVE, None, TicketNotFoundError),
        (ACTIVE, replace(TICKET, status="closed"), PriorityStateError),
        (ACTIVE, replace(TICKET, status="resolved"), PriorityStateError),
        (ACTIVE, replace(TICKET, priority="high"), StaleSuggestionError),
        (
            ACTIVE,
            replace(TICKET, updated_at=TICKET.updated_at + timedelta(seconds=1)),
            StaleSuggestionError,
        ),
    ],
)
def test_recheck_after_provider(prepared, access, ticket, error):
    service, repo, tx, snapshot = prepared
    repo.lock_context.return_value = TicketPriorityContext(access, ticket)
    with pytest.raises(error):
        service.save_pending(snapshot=snapshot, suggestion=OUTPUT, **RUN)
    repo.lock_context.assert_called_once_with(**SCOPE)
    repo.add_pending.assert_not_called()
    tx.rollback.assert_called_once()
    tx.commit.assert_not_called()


def test_invalid_copy_fails_before_database_access(prepared):
    service, repo, tx, snapshot = prepared
    invalid = OUTPUT.model_copy(update={"priority": "super_urgent"})
    with pytest.raises(ValidationError):
        service.save_pending(snapshot=snapshot, suggestion=invalid, **RUN)
    repo.lock_context.assert_not_called()
    repo.add_pending.assert_not_called()
    tx.commit.assert_not_called()


@pytest.mark.parametrize("stage", ["lock_context", "add_pending", "commit"])
def test_concurrency_failure_rolls_back(prepared, stage):
    service, repo, tx, snapshot = prepared
    getattr(
        tx if stage == "commit" else repo, stage
    ).side_effect = TicketConcurrencyError
    with pytest.raises(SuggestionBusyError):
        service.save_pending(snapshot=snapshot, suggestion=OUTPUT, **RUN)
    tx.rollback.assert_called_once()
