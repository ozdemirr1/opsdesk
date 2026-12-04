"""Single bounded broker attempt; never expose transport exception details."""

from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

from opsdesk.jobs.dispatch import PermanentPublishError, TemporaryPublishError
from opsdesk.jobs.tasks import DURABLE_TASK_NAME


class CeleryNotificationPublisher:
    def __init__(self, app):
        self.app = app

    def __call__(self, event_id):
        try:
            with self.app.connection_for_write() as connection:
                connection.ensure_connection(max_retries=0, timeout=3)
                self.app.send_task(
                    DURABLE_TASK_NAME,
                    args=[str(event_id)],
                    connection=connection,
                    retry=False,
                    ignore_result=True,
                )
        except OperationalError, RedisError, OSError:
            raise TemporaryPublishError("Broker unavailable") from None
        except ValueError, TypeError:
            raise PermanentPublishError("Publication configuration invalid") from None
