from celery import Celery

from opsdesk.jobs.config import JobSettings
from opsdesk.jobs.tasks import register_tasks


def create_celery(settings: JobSettings) -> Celery:
    app = Celery(
        "opsdesk.jobs",
        broker=f"redis://{settings.broker_host}:{settings.broker_port}/0",
        set_as_current=False,
    )
    app.conf.update(
        task_default_queue=settings.queue,
        task_serializer="json",
        accept_content=["json"],
        result_backend=None,
        task_ignore_result=True,
        task_publish_retry=False,
        broker_connection_retry_on_startup=False,
        broker_connection_timeout=settings.socket_timeout_seconds,
        broker_transport_options={
            "socket_connect_timeout": settings.socket_timeout_seconds,
            "socket_timeout": settings.socket_timeout_seconds,
        },
        worker_prefetch_multiplier=1,
        worker_enable_remote_control=False,
    )
    register_tasks(app)
    return app
