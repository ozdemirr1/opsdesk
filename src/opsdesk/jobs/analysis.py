"""Claim work, release the session for inference, then commit one pending suggestion."""

from collections.abc import Callable
from dataclasses import dataclass, field
from time import perf_counter
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select, text

from opsdesk.db.models import AnalysisJobRow
from opsdesk.db.repositories.ticket_suggestions import (
    SqlAlchemyTicketSuggestionRepository,
)
from opsdesk.db.repositories.tickets import LOCK_TIMEOUT_STATEMENT
from opsdesk.tickets.analysis import AnalysisJobErrorCode
from opsdesk.tickets.models import Ticket
from opsdesk.tickets.priority import (
    PriorityPermissionError,
    PriorityStateError,
    require_priority_ticket,
)
from opsdesk.tickets.services import (
    TicketActorUnavailableError,
    TicketNotFoundError,
    TicketOrganizationAccessDeniedError,
    TicketOrganizationSuspendedError,
)
from opsdesk.tickets.suggestion import (
    SuggestionIncomplete,
    SuggestionInvalidOutput,
    SuggestionRefused,
    SuggestionTokenLimitExceeded,
    TicketSuggestion,
)


@dataclass(frozen=True, slots=True)
class AnalysisOutput:
    suggestion: TicketSuggestion = field(repr=False)
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


def _locked_job(session, job_id: UUID) -> AnalysisJobRow | None:
    session.execute(text(LOCK_TIMEOUT_STATEMENT))
    return session.scalar(
        select(AnalysisJobRow).where(AnalysisJobRow.job_id == job_id).with_for_update()
    )


def _fail(job: AnalysisJobRow, code: AnalysisJobErrorCode) -> str:
    job.status = "failed"
    job.error_code = code
    job.completed_at = func.clock_timestamp()
    return code


def _authorized_ticket(repository, job: AnalysisJobRow) -> Ticket | None:
    context = repository.lock_context(
        actor_user_id=job.user_id,
        organization_id=job.organization_id,
        ticket_id=job.ticket_id,
    )
    try:
        ticket = require_priority_ticket(context)
    except (
        TicketActorUnavailableError,
        TicketOrganizationAccessDeniedError,
        TicketOrganizationSuspendedError,
        PriorityPermissionError,
    ):
        _fail(job, "access_denied")
        return None
    except TicketNotFoundError, PriorityStateError:
        _fail(job, "ticket_unavailable")
        return None
    if context.access.actor_membership.membership_id != job.requested_by_membership_id:
        _fail(job, "access_denied")
        return None
    return ticket


def _record_failure(factory, job_id: UUID, code: AnalysisJobErrorCode) -> str:
    # Use a fresh transaction after a provider error or a rolled-back write.
    with factory.begin() as session:
        job = _locked_job(session, job_id)
        if job is None or job.status != "running":
            return "skipped"
        return _fail(job, code)


def _complete(
    factory, job_id: UUID, original: Ticket, output: AnalysisOutput, duration_ms: int
) -> str:
    with factory.begin() as session:
        job = _locked_job(session, job_id)
        if job is None or job.status != "running":
            return "skipped"
        repository = SqlAlchemyTicketSuggestionRepository(session)
        current = _authorized_ticket(repository, job)
        if current is None:
            return job.error_code
        if current != original:
            return _fail(job, "stale_ticket")
        # Reuse the flush-only repository. The synchronous service would commit early.
        repository.add_pending(
            organization_id=current.organization_id,
            ticket_id=current.ticket_id,
            job_id=job_id,
            suggestion=output.suggestion,
            original_priority=current.priority,
            model=output.model,
            prompt_version="v1",
            input_tokens=output.input_tokens,
            output_tokens=output.output_tokens,
            duration_ms=duration_ms,
        )
        job.status = "completed"
        job.completed_at = func.clock_timestamp()
    return "completed"


def process_analysis(
    factory, job_id: UUID, provider: Callable[[str], AnalysisOutput]
) -> str:
    with factory.begin() as session:
        job = _locked_job(session, job_id)
        if job is None or job.status != "queued":
            return "skipped"
        ticket = _authorized_ticket(SqlAlchemyTicketSuggestionRepository(session), job)
        if ticket is None:
            return job.error_code
        job.status = "running"
        job.started_at = func.clock_timestamp()

    # No open session or row lock while the provider is running.
    started = perf_counter()
    try:
        result = provider(f"Title: {ticket.title}\nDescription: {ticket.description}")
        output = AnalysisOutput(
            TicketSuggestion.model_validate(result.suggestion),
            result.model,
            result.input_tokens,
            result.output_tokens,
        )
    except SuggestionRefused:
        return _record_failure(factory, job_id, "suggestion_refused")
    except SuggestionTokenLimitExceeded:
        return _record_failure(factory, job_id, "token_limit")
    except SuggestionIncomplete:
        return _record_failure(factory, job_id, "suggestion_incomplete")
    except ValidationError, SuggestionInvalidOutput:
        return _record_failure(factory, job_id, "suggestion_invalid")
    except TimeoutError:
        return _record_failure(factory, job_id, "outcome_unknown")
    except Exception:
        return _record_failure(factory, job_id, "provider_error")

    try:
        return _complete(
            factory, job_id, ticket, output, round((perf_counter() - started) * 1000)
        )
    except Exception:
        _record_failure(factory, job_id, "internal_error")
        raise RuntimeError("Analysis persistence failed") from None
