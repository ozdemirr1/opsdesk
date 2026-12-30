"""Explicit test-only analysis provider. No OpenAI client or credentials."""

from celery import current_task
from celery.utils.log import get_task_logger
from sqlalchemy import text

from opsdesk.config import Settings
from opsdesk.db.config import IntegrationDatabaseSettings
from opsdesk.db.connection import create_integration_engine
from opsdesk.jobs.analysis import AnalysisOutput
from opsdesk.jobs.config import JobSettings
from opsdesk.tickets.suggestion import TicketSuggestion

logger = get_task_logger(__name__)


def simulation_engine():
    if Settings().environment != "test" or not JobSettings().enable_analysis_simulation:
        raise ValueError("Analysis simulation is disabled")
    settings = IntegrationDatabaseSettings()
    if settings.username != "opsdesk_product_test_runner":
        raise ValueError("Unexpected analysis test role")
    engine = create_integration_engine(settings)
    try:
        with engine.connect() as connection:
            verified = connection.scalar(
                text("""
                SELECT current_database() = 'opsdesk_product_test'
                   AND current_user = 'opsdesk_product_test_runner'
                   AND host(inet_server_addr()) = '127.0.0.1'
                   AND inet_server_port() = 5432
                   AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
                FROM pg_roles WHERE rolname = current_user
            """)
            )
            if not verified:
                raise ValueError("Unexpected analysis test target")
    except Exception:
        engine.dispose()
        raise
    return engine


def simulate_suggestion(ticket_text: str) -> AnalysisOutput:
    # The task logger adds the Celery task ID. Keep ticket text out of the log.
    logger.info("analysis_fake_provider_called task_id=%s", current_task.request.id)
    return AnalysisOutput(
        suggestion=TicketSuggestion(
            summary="Synthetic ticket for the worker simulation.",
            category="ticket_management",
            priority="urgent",
            reason="Fixed synthetic proposal for a delivery test.",
            needs_human_review=True,
        ),
        model="simulated-analysis-v1",
    )
