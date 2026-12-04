from typing import Protocol

from opsdesk.tickets.models import (
    NewTicket,
    Ticket,
    TicketCreationContext,
)
from opsdesk.tickets.read_models import (
    TicketDetailRead,
    TicketFilters,
    TicketListRead,
    TicketStatsRead,
)


class TicketConcurrencyError(Exception):
    pass


class TicketCreationRepository(Protocol):
    def lock_creation_context(
        self,
        *,
        organization_id: int,
        actor_user_id: int,
    ) -> TicketCreationContext | None: ...

    def create(
        self,
        new_ticket: NewTicket,
    ) -> Ticket:
        """Stage the Ticket and notification intent together; do not commit or publish."""
        ...


class TicketTransaction(Protocol):
    def commit(self) -> None: ...

    def rollback(self) -> None: ...


class TicketReadRepository(Protocol):
    def stats_access_for_actor(
        self, *, actor_user_id: int, organization_id: int
    ) -> TicketStatsRead: ...

    def stats_for_actor(
        self, *, actor_user_id: int, organization_id: int
    ) -> TicketStatsRead: ...

    def list_for_actor(
        self,
        *,
        actor_user_id: int,
        organization_id: int,
        filters: TicketFilters,
        limit: int,
        offset: int,
    ) -> TicketListRead: ...

    def get_for_actor(
        self,
        *,
        actor_user_id: int,
        organization_id: int,
        ticket_id: int,
    ) -> TicketDetailRead: ...
