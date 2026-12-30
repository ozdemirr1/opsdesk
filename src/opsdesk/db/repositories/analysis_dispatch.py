"""An analysis outbox uses the unique job UUID as its dispatch identity."""

from sqlalchemy import func, update

from opsdesk.db.models import AnalysisJobRow, AnalysisOutboxRow
from opsdesk.db.repositories.dispatch import DispatchStore


class AnalysisDispatchStore(DispatchStore):
    model = AnalysisOutboxRow
    key_name = "job_id"

    def on_failure(self, session, identity):
        # A broker acknowledgement can be lost after actual delivery.
        # Never overwrite the result of a worker that already claimed the job.
        session.execute(
            update(AnalysisJobRow)
            .where(AnalysisJobRow.job_id == identity, AnalysisJobRow.status == "queued")
            .values(
                status="failed",
                error_code="dispatch_failed",
                completed_at=func.clock_timestamp(),
            )
        )
