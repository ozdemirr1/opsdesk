"""Run a single synchronous suggestion using a backend-selected prompt."""

from time import perf_counter
from uuid import UUID

from opsdesk.tickets.openai_suggestion import OpenAISuggestionProvider
from opsdesk.tickets.suggestion_service import (
    PersistedTicketSuggestion,
    TicketSuggestionService,
)


def generate_pending_suggestion(
    *,
    service: TicketSuggestionService,
    provider: OpenAISuggestionProvider,
    prompt_version: str,
    actor_user_id: int,
    organization_id: int,
    ticket_id: int,
    job_id: UUID,
) -> PersistedTicketSuggestion:
    snapshot = service.prepare(
        actor_user_id=actor_user_id,
        organization_id=organization_id,
        ticket_id=ticket_id,
        job_id=job_id,
    )
    # Only the authorized ticket content crosses the provider boundary.
    ticket = snapshot.ticket
    text = f"Title: {ticket.title}\nDescription: {ticket.description}"
    started = perf_counter()
    response = provider.request_suggestion(text)
    suggestion = provider.parse_suggestion(response)
    elapsed_ms = round((perf_counter() - started) * 1000)
    usage = response.usage
    return service.save_pending(
        snapshot=snapshot,
        suggestion=suggestion,
        model=response.model,
        prompt_version=prompt_version,
        input_tokens=usage.input_tokens if usage is not None else None,
        output_tokens=usage.output_tokens if usage is not None else None,
        duration_ms=elapsed_ms,
    )
