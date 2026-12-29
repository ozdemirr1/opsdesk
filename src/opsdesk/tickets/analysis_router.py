from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from opsdesk.api.errors import ApiError
from opsdesk.api.transport import JsonAPIRoute
from opsdesk.db.repositories.analysis import SqlAlchemyAnalysisJobRepository
from opsdesk.db.repositories.tickets import SqlAlchemyTicketTransaction
from opsdesk.db.session import session_scope
from opsdesk.identity.dependencies import get_current_user
from opsdesk.identity.models import User
from opsdesk.tickets.analysis import (
    AnalysisBusyError,
    AnalysisConflictError,
    AnalysisJobService,
    AnalysisJobStatus,
    AnalysisQuotaError,
)
from opsdesk.tickets.models import TicketPriority
from opsdesk.tickets.priority import PriorityPermissionError, PriorityStateError
from opsdesk.tickets.schemas import PositiveBigInt
from opsdesk.tickets.services import (
    TicketActorUnavailableError,
    TicketNotFoundError,
    TicketOrganizationAccessDeniedError,
    TicketOrganizationSuspendedError,
)
from opsdesk.tickets.suggestion import TicketCategory
from opsdesk.tickets.suggestion_service import SuggestionReviewStatus

router = APIRouter(route_class=JsonAPIRoute)
JOBS = "/organizations/{organization_id}/tickets/{ticket_id}/analysis-jobs"


class JobReceipt(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    job_id: UUID
    organization_id: int
    ticket_id: int
    status: AnalysisJobStatus
    created_at: AwareDatetime


class SuggestionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    suggestion_id: int
    summary: str
    category: TicketCategory
    suggested_priority: TicketPriority
    original_priority: TicketPriority
    reason: str
    needs_human_review: bool
    review_status: SuggestionReviewStatus
    created_at: AwareDatetime


class JobFailure(BaseModel):
    code: str
    message: str
    details: list[dict[str, str]] = Field(default_factory=list)


class JobDetail(JobReceipt):
    started_at: AwareDatetime | None
    completed_at: AwareDatetime | None
    suggestion: SuggestionView | None
    error: JobFailure | None


def get_analysis_service(request: Request) -> Iterator[AnalysisJobService]:
    state = request.app.state
    with session_scope(state.session_factory) as session:
        yield AnalysisJobService(
            SqlAlchemyAnalysisJobRepository(session),
            SqlAlchemyTicketTransaction(session),
            user_limit=state.analysis_user_hourly_limit,
            org_limit=state.analysis_org_hourly_limit,
        )


async def require_empty_request(request: Request) -> None:
    if request.query_params:
        raise ApiError("validation_error")
    async for chunk in request.stream():
        if chunk:
            raise ApiError("validation_error")


Actor = Annotated[User, Depends(get_current_user)]
Service = Annotated[AnalysisJobService, Depends(get_analysis_service)]


@router.post(JOBS, status_code=202, responses={200: {"model": JobReceipt}})
def request_analysis(
    organization_id: PositiveBigInt,
    ticket_id: PositiveBigInt,
    request: Request,
    response: Response,
    current_user: Actor,
    empty: Annotated[None, Depends(require_empty_request)],
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", pattern=r"^[!-~]{1,128}$")
    ],
    service: Service,
) -> JobReceipt:
    if len(request.headers.getlist("idempotency-key")) != 1:
        raise ApiError("validation_error")
    try:
        job = service.request(
            actor_user_id=current_user.user_id,
            organization_id=organization_id,
            ticket_id=ticket_id,
            idempotency_key=idempotency_key,
        )
    except TicketActorUnavailableError:
        raise ApiError("unauthenticated") from None
    except TicketOrganizationAccessDeniedError:
        raise ApiError("organization_access_denied") from None
    except TicketOrganizationSuspendedError:
        raise ApiError("organization_suspended") from None
    except TicketNotFoundError:
        raise ApiError("ticket_not_found") from None
    except PriorityPermissionError:
        raise ApiError("permission_denied") from None
    except PriorityStateError, AnalysisConflictError:
        raise ApiError("state_conflict") from None
    except AnalysisQuotaError:
        raise ApiError("rate_limited") from None
    except AnalysisBusyError:
        raise ApiError("concurrency_busy") from None
    response.status_code = 202 if job.status in ("queued", "running") else 200
    response.headers["Location"] = str(
        request.app.url_path_for(
            "read_analysis",
            organization_id=organization_id,
            ticket_id=ticket_id,
            job_id=job.job_id,
        )
    )
    response.headers["Cache-Control"] = "no-store"
    return JobReceipt.model_validate(job)


@router.get(JOBS + "/{job_id}")
def read_analysis(
    organization_id: PositiveBigInt,
    ticket_id: PositiveBigInt,
    job_id: UUID,
    response: Response,
    current_user: Actor,
    empty: Annotated[None, Depends(require_empty_request)],
    service: Service,
) -> JobDetail:
    try:
        result = service.read(
            actor_user_id=current_user.user_id,
            organization_id=organization_id,
            ticket_id=ticket_id,
            job_id=job_id,
        )
    except AnalysisBusyError:
        raise ApiError("concurrency_busy") from None
    if result is None:
        raise ApiError("not_found")
    job = result.job
    error = None
    if job.status == "failed":
        error = JobFailure(
            code=job.error_code, message="Analysis failed. Review the ticket manually."
        )
    response.headers["Cache-Control"] = "no-store"
    return JobDetail(
        **JobReceipt.model_validate(job).model_dump(),
        started_at=job.started_at,
        completed_at=job.completed_at,
        suggestion=result.suggestion,
        error=error,
    )
