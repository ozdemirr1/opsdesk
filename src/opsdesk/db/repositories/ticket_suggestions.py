from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from opsdesk.db.models import OrganizationMembershipRow, TicketRow, TicketSuggestionRow
from opsdesk.db.repositories.ticket_priority import SqlAlchemyTicketPriorityRepository
from opsdesk.db.repositories.ticket_visibility import visible_statement
from opsdesk.db.repositories.tickets import _raise_database_error
from opsdesk.tickets.models import TicketPriority
from opsdesk.tickets.priority import PRIORITY_ROLES, TicketPriorityContext
from opsdesk.tickets.suggestion import TicketSuggestion
from opsdesk.tickets.suggestion_service import PersistedTicketSuggestion


def suggestion_value(row: TicketSuggestionRow) -> PersistedTicketSuggestion:
    return PersistedTicketSuggestion(
        **{c.name: getattr(row, c.name) for c in TicketSuggestionRow.__table__.c}
    )


class SqlAlchemyTicketSuggestionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_context(
        self, *, actor_user_id: int, organization_id: int, ticket_id: int
    ) -> TicketPriorityContext | None:
        return SqlAlchemyTicketPriorityRepository(self._session).lock_context(
            actor_user_id=actor_user_id,
            organization_id=organization_id,
            ticket_id=ticket_id,
        )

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
    ) -> PersistedTicketSuggestion:
        row = TicketSuggestionRow(
            organization_id=organization_id,
            ticket_id=ticket_id,
            job_id=job_id,
            summary=suggestion.summary,
            category=suggestion.category,
            suggested_priority=suggestion.priority,
            original_priority=original_priority,
            reason=suggestion.reason,
            needs_human_review=suggestion.needs_human_review,
            model=model,
            prompt_version=prompt_version,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            duration_ms=duration_ms,
        )
        try:
            self._session.add(row)
            self._session.flush()
            return suggestion_value(row)
        except DBAPIError as error:
            _raise_database_error(error)

    def get_for_ticket(
        self,
        *,
        actor_user_id: int,
        organization_id: int,
        ticket_id: int,
        suggestion_id: int,
    ) -> PersistedTicketSuggestion | None:
        # Check staff visibility and the suggestion in a single statement snapshot.
        staff_ticket = visible_statement(actor_user_id, organization_id).where(
            TicketRow.ticket_id == ticket_id,
            OrganizationMembershipRow.role.in_(PRIORITY_ROLES),
        )
        statement = (
            select(TicketSuggestionRow)
            .where(
                TicketSuggestionRow.organization_id == organization_id,
                TicketSuggestionRow.ticket_id == ticket_id,
                TicketSuggestionRow.suggestion_id == suggestion_id,
                staff_ticket.exists(),
            )
            .execution_options(populate_existing=True)
        )
        try:
            row = self._session.scalar(statement)
            return None if row is None else suggestion_value(row)
        except DBAPIError as error:
            _raise_database_error(error)
