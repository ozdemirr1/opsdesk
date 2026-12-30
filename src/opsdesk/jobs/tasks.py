import os

from celery.utils.log import get_task_logger

logger = get_task_logger(__name__)
TASK_NAME = "opsdesk.notifications.simulate"


def register_tasks(app):
    @app.task(name=TASK_NAME, bind=True, max_retries=0, shared=False)
    def simulate_notification(self, ticket_id: int):
        # Synthetic identifier only: no DB lookup, authorization or email delivery.
        if type(ticket_id) is not int or not 1 <= ticket_id <= 2**63 - 1:
            raise ValueError("A positive synthetic Ticket ID is required")
        logger.info(
            "notification_simulated ticket_id=%s task_id=%s worker_pid=%s",
            ticket_id,
            self.request.id,
            os.getpid(),
        )


DURABLE_TASK_NAME = "opsdesk.notifications.process_event"


def register_durable_task(app):
    @app.task(name=DURABLE_TASK_NAME, bind=True, max_retries=0, shared=False)
    def process_event(self, event_id: str):
        from sqlalchemy.exc import SQLAlchemyError

        from opsdesk.db.config import DatabaseSettings
        from opsdesk.db.connection import create_database_engine
        from opsdesk.db.session import create_session_factory
        from opsdesk.jobs.notifications import parse_event_id, process_notification

        identity = parse_event_id(event_id)
        # Construct in the child task process, never share prefork connections.
        engine = create_database_engine(DatabaseSettings())
        try:
            created = process_notification(create_session_factory(engine), identity)
        except SQLAlchemyError:
            raise RuntimeError(
                "Notification persistence failed; details withheld"
            ) from None
        finally:
            engine.dispose()
        logger.info(
            "notification_%s event_id=%s task_id=%s",
            "simulated" if created else "duplicate",
            identity,
            self.request.id,
        )


ANALYSIS_TASK_NAME = "opsdesk.analysis.process_job"


def register_analysis_task(app):
    @app.task(name=ANALYSIS_TASK_NAME, bind=True, max_retries=0, shared=False)
    def process_job(self, job_id: str):
        from uuid import UUID

        from opsdesk.db.session import create_session_factory
        from opsdesk.jobs.analysis import process_analysis
        from opsdesk.jobs.analysis_simulation import (
            simulate_suggestion,
            simulation_engine,
        )

        if not isinstance(job_id, str):
            raise ValueError("A job UUID is required")
        try:
            identity = UUID(job_id)
        except ValueError:
            raise ValueError("A job UUID is required") from None
        try:
            engine = simulation_engine()
            try:
                outcome = process_analysis(
                    create_session_factory(engine), identity, simulate_suggestion
                )
            finally:
                engine.dispose()
        except Exception:
            raise RuntimeError("Analysis worker failed; details withheld") from None
        logger.info(
            "analysis_finished job_id=%s task_id=%s outcome=%s",
            identity,
            self.request.id,
            outcome,
        )
