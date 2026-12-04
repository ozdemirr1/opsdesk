"""Opt-in synthetic failures; never registered in production."""

import time

from billiard.exceptions import SoftTimeLimitExceeded
from celery.utils.log import get_task_logger

from opsdesk.jobs.retry import (
    MAX_RETRIES,
    PermanentNotificationError,
    TemporaryNotificationError,
    retry_delay,
)

logger = get_task_logger(__name__)
LAB_TASK = "opsdesk.lab.notification_failure"


def register_lab_tasks(app):
    @app.task(
        name=LAB_TASK,
        bind=True,
        shared=False,
        max_retries=MAX_RETRIES,
        soft_time_limit=2,
        time_limit=4,
    )
    def notification_failure(self, scenario: str):
        if scenario not in (
            "eventual_success",
            "permanent",
            "exhausted",
            "soft_timeout",
            "hard_timeout",
        ):
            raise PermanentNotificationError("Unknown synthetic scenario")
        attempt = self.request.retries + 1
        logger.info(
            "lab_attempt task_id=%s attempt=%s scenario=%s",
            self.request.id,
            attempt,
            scenario,
        )
        try:
            if scenario == "permanent":
                raise PermanentNotificationError("Synthetic invalid input")
            if scenario in ("soft_timeout", "hard_timeout"):
                try:
                    time.sleep(10)
                except SoftTimeLimitExceeded:
                    logger.warning("lab_soft_timeout task_id=%s", self.request.id)
                    if scenario == "soft_timeout":
                        raise
                    # Deliberately ignore soft limit only in this isolated lab.
                    time.sleep(10)
            if scenario == "exhausted" or (
                scenario == "eventual_success" and attempt <= 2
            ):
                raise TemporaryNotificationError("Synthetic transient failure")
        except TemporaryNotificationError as exc:
            if self.request.retries >= MAX_RETRIES:
                logger.error(
                    "lab_exhausted task_id=%s attempts=%s", self.request.id, attempt
                )
                raise
            delay = retry_delay(self.request.retries)
            logger.info("lab_retry task_id=%s countdown=%.3f", self.request.id, delay)
            raise self.retry(exc=exc, countdown=delay)
        logger.info(
            "notification_simulated task_id=%s attempt=%s", self.request.id, attempt
        )
