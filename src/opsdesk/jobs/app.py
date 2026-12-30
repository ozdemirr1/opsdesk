from celery import Celery

from opsdesk.config import Settings
from opsdesk.jobs.config import JobSettings
from opsdesk.jobs.tasks import (
    register_analysis_task,
    register_durable_task,
    register_tasks,
)


def create_celery(settings: JobSettings) -> Celery:
    if settings.enable_lab_tasks and Settings().environment == "production":
        raise ValueError("Lab tasks are forbidden in production")
    if settings.enable_analysis_simulation and Settings().environment != "test":
        raise ValueError("Analysis simulation requires the test environment")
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
        task_soft_time_limit=5,
        task_time_limit=10,
        worker_prefetch_multiplier=1,
        worker_enable_remote_control=False,
    )
    register_tasks(app)
    register_durable_task(app)
    if settings.enable_analysis_simulation:
        register_analysis_task(app)
    if settings.enable_lab_tasks:
        from opsdesk.jobs.lab_tasks import register_lab_tasks

        register_lab_tasks(app)
    return app
