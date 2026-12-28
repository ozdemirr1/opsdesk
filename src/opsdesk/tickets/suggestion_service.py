from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from opsdesk.tickets.models import Ticket, TicketPriority
from opsdesk.tickets.priority import TicketPriorityContext, require_priority_ticket
from opsdesk.tickets.repositories import TicketConcurrencyError, TicketTransaction
from opsdesk.tickets.suggestion import TicketCategory, TicketSuggestion

SuggestionReviewStatus = Literal["pending", "accepted", "rejected"]


@dataclass(frozen=True, slots=True)
class SuggestionSnapshot:
    """Internal, short-lived input captured before calling the provider."""

    actor_user_id: int
    job_id: UUID
    ticket: Ticket = field(repr=False)


@dataclass(frozen=True, slots=True)
class PersistedTicketSuggestion:
    suggestion_id: int
    organization_id: int
    ticket_id: int
    job_id: UUID
    summary: str
    category: TicketCategory
    suggested_priority: TicketPriority
    original_priority: TicketPriority
    reason: str
    needs_human_review: bool
    model: str
    prompt_version: str
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int
    review_status: SuggestionReviewStatus
    created_at: datetime
    reviewed_at: datetime | None
    reviewer_membership_id: int | None


class TicketSuggestionRepository(Protocol):
    def lock_context(
        self, *, actor_user_id: int, organization_id: int, ticket_id: int
    ) -> TicketPriorityContext | None: ...

    def add_pending(
        self,
        *,
        organization_id: int,
        ticket_id: int,
        job_id: UUID,
        suggestion: TicketSuggestion,
        original_priority: TicketPriority,
        model: str,
        prompt_version: str,
        input_tokens: int | None,
        output_tokens: int | None,
        duration_ms: int,
    ) -> PersistedTicketSuggestion: ...

    def get_for_ticket(
        self,
        *,
        actor_user_id: int,
        organization_id: int,
        ticket_id: int,
        suggestion_id: int,
    ) -> PersistedTicketSuggestion | None:
        """Return a row only within the active staff member's ticket scope."""
        ...


class StaleSuggestionError(Exception):
    pass


class SuggestionBusyError(Exception):
    pass


class TicketSuggestionService:
    def __init__(
        self, repository: TicketSuggestionRepository, transaction: TicketTransaction
    ):
        self._repository = repository
        self._transaction = transaction

    @contextmanager
    def _transaction_scope(self) -> Iterator[None]:
        try:
            yield
            self._transaction.commit()
        except TicketConcurrencyError:
            self._transaction.rollback()
            raise SuggestionBusyError from None
        except Exception:
            self._transaction.rollback()
            raise

    def _lock_ticket(
        self, actor_user_id: int, organization_id: int, ticket_id: int
    ) -> Ticket:
        context = self._repository.lock_context(
            actor_user_id=actor_user_id,
            organization_id=organization_id,
            ticket_id=ticket_id,
        )
        return require_priority_ticket(context)

    def prepare(
        self, *, actor_user_id: int, organization_id: int, ticket_id: int, job_id: UUID
    ) -> SuggestionSnapshot:
        """Release all locks before the caller starts the network request."""
        with self._transaction_scope():
            ticket = self._lock_ticket(actor_user_id, organization_id, ticket_id)
            return SuggestionSnapshot(actor_user_id, job_id, ticket)

    def save_pending(
        self,
        *,
        snapshot: SuggestionSnapshot,
        suggestion: TicketSuggestion,
        model: str,
        prompt_version: str,
        duration_ms: int,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> PersistedTicketSuggestion:
        suggestion = TicketSuggestion.model_validate(suggestion)
        original = snapshot.ticket
        with self._transaction_scope():
            current = self._lock_ticket(
                snapshot.actor_user_id, original.organization_id, original.ticket_id
            )
            if current != original:
                raise StaleSuggestionError
            return self._repository.add_pending(
                organization_id=current.organization_id,
                ticket_id=current.ticket_id,
                job_id=snapshot.job_id,
                suggestion=suggestion,
                original_priority=original.priority,
                model=model,
                prompt_version=prompt_version,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                duration_ms=duration_ms,
            )

    def get_for_ticket(
        self,
        *,
        actor_user_id: int,
        organization_id: int,
        ticket_id: int,
        suggestion_id: int,
    ) -> PersistedTicketSuggestion | None:
        with self._transaction_scope():
            return self._repository.get_for_ticket(
                actor_user_id=actor_user_id,
                organization_id=organization_id,
                ticket_id=ticket_id,
                suggestion_id=suggestion_id,
            )
