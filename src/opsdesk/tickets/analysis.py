"""Admission and status of a ticket analysis. No broker or provider IO here."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID

from opsdesk.tickets.priority import (
    TicketPriorityContext,
    require_priority_state,
    require_staff_ticket,
)
from opsdesk.tickets.repositories import TicketConcurrencyError, TicketTransaction
from opsdesk.tickets.suggestion_service import PersistedTicketSuggestion

AnalysisJobErrorCode = Literal[
    "dispatch_failed",
    "access_denied",
    "ticket_unavailable",
    "stale_ticket",
    "suggestion_refused",
    "suggestion_incomplete",
    "suggestion_invalid",
    "token_limit",
    "provider_error",
    "outcome_unknown",
    "internal_error",
]
AnalysisJobStatus = Literal["queued", "running", "completed", "failed"]


@dataclass(frozen=True, slots=True)
class AnalysisJob:
    job_id: UUID
    organization_id: int
    ticket_id: int
    user_id: int
    requested_by_membership_id: int
    idempotency_key: str = field(repr=False)
    status: AnalysisJobStatus
    error_code: AnalysisJobErrorCode | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    job: AnalysisJob
    suggestion: PersistedTicketSuggestion | None = field(repr=False)


class AnalysisJobRepository(Protocol):
    def lock_context(
        self, *, actor_user_id: int, organization_id: int, ticket_id: int
    ) -> TicketPriorityContext | None: ...

    def find_by_idempotency_key(
        self, *, organization_id: int, user_id: int, idempotency_key: str
    ) -> AnalysisJob | None: ...

    def count_jobs(
        self, *, organization_id: int, user_id: int, window: timedelta
    ) -> tuple[int, int]:
        """Return user and organization counts at the same database instant."""
        ...

    def create_job_with_outbox(
        self,
        *,
        organization_id: int,
        ticket_id: int,
        user_id: int,
        requested_by_membership_id: int,
        idempotency_key: str,
    ) -> AnalysisJob | None:
        """Stage both records, or return None if the request key already exists."""
        ...

    def read_for_staff(
        self, *, actor_user_id: int, organization_id: int, ticket_id: int, job_id: UUID
    ) -> AnalysisResult | None: ...


class AnalysisConflictError(Exception):
    pass


class AnalysisQuotaError(Exception):
    pass


class AnalysisBusyError(Exception):
    pass


def _same_request(job: AnalysisJob, ticket_id: int) -> AnalysisJob:
    if job.ticket_id != ticket_id:
        raise AnalysisConflictError
    return job


class AnalysisJobService:
    def __init__(
        self,
        repository: AnalysisJobRepository,
        transaction: TicketTransaction,
        *,
        user_limit: int,
        org_limit: int,
    ):
        self._repository = repository
        self._transaction = transaction
        self._user_limit = user_limit
        self._org_limit = org_limit

    def request(
        self,
        *,
        actor_user_id: int,
        organization_id: int,
        ticket_id: int,
        idempotency_key: str,
    ) -> AnalysisJob:
        try:
            job = self._admit(
                actor_user_id, organization_id, ticket_id, idempotency_key
            )
            self._transaction.commit()
            return job
        except TicketConcurrencyError:
            self._transaction.rollback()
            raise AnalysisBusyError from None
        except Exception:
            self._transaction.rollback()
            raise

    def _admit(self, actor: int, org: int, ticket_id: int, key: str) -> AnalysisJob:
        # All writers lock the organization before reading quota usage.
        context = self._repository.lock_context(
            actor_user_id=actor, organization_id=org, ticket_id=ticket_id
        )
        ticket = require_staff_ticket(context)

        def existing() -> AnalysisJob | None:
            return self._repository.find_by_idempotency_key(
                organization_id=org, user_id=actor, idempotency_key=key
            )

        prior = existing()
        if prior is not None:
            return _same_request(prior, ticket_id)

        require_priority_state(ticket)
        user_count, org_count = self._repository.count_jobs(
            organization_id=org, user_id=actor, window=timedelta(hours=1)
        )
        if user_count >= self._user_limit or org_count >= self._org_limit:
            raise AnalysisQuotaError
        job = self._repository.create_job_with_outbox(
            organization_id=org,
            ticket_id=ticket_id,
            user_id=actor,
            requested_by_membership_id=context.access.actor_membership.membership_id,
            idempotency_key=key,
        )
        if job is not None:
            return job
        # The targeted ON CONFLICT leaves this transaction and its locks intact.
        winner = existing()
        if winner is None:
            raise AnalysisBusyError
        return _same_request(winner, ticket_id)

    def read(
        self, *, actor_user_id: int, organization_id: int, ticket_id: int, job_id: UUID
    ) -> AnalysisResult | None:
        try:
            return self._repository.read_for_staff(
                actor_user_id=actor_user_id,
                organization_id=organization_id,
                ticket_id=ticket_id,
                job_id=job_id,
            )
        except TicketConcurrencyError:
            raise AnalysisBusyError from None
