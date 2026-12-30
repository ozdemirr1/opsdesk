from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from opsdesk.db.models import (
    AnalysisJobRow,
    AnalysisOutboxRow,
    OrganizationMembershipRow,
    TicketRow,
    TicketSuggestionRow,
)
from opsdesk.db.repositories.ticket_priority import SqlAlchemyTicketPriorityRepository
from opsdesk.db.repositories.ticket_suggestions import suggestion_value
from opsdesk.db.repositories.ticket_visibility import visible_statement
from opsdesk.db.repositories.tickets import _raise_database_error
from opsdesk.tickets.analysis import AnalysisJob, AnalysisResult
from opsdesk.tickets.priority import PRIORITY_ROLES, TicketPriorityContext


def _job(row: AnalysisJobRow) -> AnalysisJob:
    return AnalysisJob(
        **{c.name: getattr(row, c.name) for c in AnalysisJobRow.__table__.c}
    )


class SqlAlchemyAnalysisJobRepository:
    def __init__(self, session: Session):
        self._session = session

    def lock_context(
        self, *, actor_user_id: int, organization_id: int, ticket_id: int
    ) -> TicketPriorityContext | None:
        return SqlAlchemyTicketPriorityRepository(self._session).lock_context(
            actor_user_id=actor_user_id,
            organization_id=organization_id,
            ticket_id=ticket_id,
        )

    def find_by_idempotency_key(
        self, *, organization_id: int, user_id: int, idempotency_key: str
    ) -> AnalysisJob | None:
        statement = (
            select(AnalysisJobRow)
            .filter_by(
                organization_id=organization_id,
                user_id=user_id,
                idempotency_key=idempotency_key,
            )
            .execution_options(populate_existing=True)
        )
        try:
            row = self._session.scalar(statement)
            return _job(row) if row is not None else None
        except DBAPIError as error:
            _raise_database_error(error)

    def count_jobs(
        self, *, organization_id: int, user_id: int, window: timedelta
    ) -> tuple[int, int]:
        statement = select(
            func.count().filter(AnalysisJobRow.user_id == user_id),
            func.count(),
        ).where(
            AnalysisJobRow.organization_id == organization_id,
            AnalysisJobRow.created_at >= func.statement_timestamp() - window,
        )
        try:
            user, organization = self._session.execute(statement).one()
            return user, organization
        except DBAPIError as error:
            _raise_database_error(error)

    def create_job_with_outbox(
        self,
        *,
        organization_id: int,
        ticket_id: int,
        user_id: int,
        requested_by_membership_id: int,
        idempotency_key: str,
    ) -> AnalysisJob | None:
        statement = (
            insert(AnalysisJobRow)
            .values(
                job_id=uuid4(),
                organization_id=organization_id,
                ticket_id=ticket_id,
                user_id=user_id,
                requested_by_membership_id=requested_by_membership_id,
                idempotency_key=idempotency_key,
            )
            .on_conflict_do_nothing(
                constraint="uq_analysis_jobs_org_user_idempotency_key"
            )
            .returning(AnalysisJobRow)
        )
        try:
            row = self._session.scalar(statement)
            if row is None:
                return None
            self._session.add(
                AnalysisOutboxRow(
                    outbox_id=uuid4(),
                    organization_id=organization_id,
                    job_id=row.job_id,
                )
            )
            self._session.flush()
            return _job(row)
        except DBAPIError as error:
            _raise_database_error(error)

    def read_for_staff(
        self, *, actor_user_id: int, organization_id: int, ticket_id: int, job_id: UUID
    ) -> AnalysisResult | None:
        # Scope the job, reviewer data and current staff access in one snapshot.
        staff = visible_statement(actor_user_id, organization_id).where(
            TicketRow.ticket_id == ticket_id,
            OrganizationMembershipRow.role.in_(PRIORITY_ROLES),
        )
        job, suggestion = AnalysisJobRow, TicketSuggestionRow
        statement = (
            select(job, suggestion)
            .outerjoin(
                suggestion,
                and_(
                    job.status == "completed",
                    suggestion.job_id == job.job_id,
                    suggestion.organization_id == job.organization_id,
                    suggestion.ticket_id == job.ticket_id,
                ),
            )
            .where(
                job.organization_id == organization_id,
                job.ticket_id == ticket_id,
                job.job_id == job_id,
                staff.exists(),
            )
            .execution_options(populate_existing=True)
        )
        try:
            row = self._session.execute(statement).one_or_none()
            if row is None:
                return None
            return AnalysisResult(
                _job(row[0]), suggestion_value(row[1]) if row[1] is not None else None
            )
        except DBAPIError as error:
            _raise_database_error(error)
