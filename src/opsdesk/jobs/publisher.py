"""Single bounded broker attempt; never expose transport exception details."""

from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

from opsdesk.jobs.dispatch import PermanentPublishError, TemporaryPublishError
from opsdesk.jobs.tasks import ANALYSIS_TASK_NAME, DURABLE_TASK_NAME


class _CeleryPublisher:
    task_name: str

    def __init__(self, app):
        self.app = app

    def __call__(self, event_id):
        try:
            with self.app.connection_for_write() as connection:
                connection.ensure_connection(max_retries=0, timeout=3)
                self.app.send_task(
                    self.task_name,
                    args=[str(event_id)],
                    connection=connection,
                    retry=False,
                    ignore_result=True,
                )
        except OperationalError, RedisError, OSError:
            raise TemporaryPublishError("Broker unavailable") from None
        except ValueError, TypeError:
            raise PermanentPublishError("Publication configuration invalid") from None


class CeleryNotificationPublisher(_CeleryPublisher):
    task_name = DURABLE_TASK_NAME


class CeleryAnalysisPublisher(_CeleryPublisher):
    task_name = ANALYSIS_TASK_NAME
