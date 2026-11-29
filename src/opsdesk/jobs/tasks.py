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
