import logging

import pytest
from pydantic import ValidationError

from opsdesk.jobs.app import create_celery
from opsdesk.jobs.config import JobSettings
from opsdesk.jobs.tasks import TASK_NAME


def test_missing_broker_is_rejected(monkeypatch):
    monkeypatch.delenv("OPSDESK_JOBS_BROKER_HOST", raising=False)
    with pytest.raises(ValidationError):
        JobSettings()


@pytest.mark.parametrize(
    "host", ["", "redis://localhost/0", "user:secret@host", "host/path"]
)
def test_broker_host_cannot_inject_url_components(host):
    with pytest.raises(ValidationError):
        JobSettings(broker_host=host)


def test_explicit_transport_has_no_results_or_publish_retries():
    with create_celery(JobSettings(broker_host="broker", broker_port=6380)) as app:
        assert app.conf.broker_url == "redis://broker:6380/0"
        assert app.conf.accept_content == ["json"]
        assert app.conf.result_backend is None
        assert app.conf.task_ignore_result
        assert not app.conf.task_publish_retry
        assert not app.conf.broker_connection_retry_on_startup
        assert app.conf.broker_transport_options["socket_timeout"] == 3
        assert app.conf.broker_transport_options["socket_connect_timeout"] == 3


def test_demo_logs_simulation_not_email_delivery(caplog):
    with create_celery(JobSettings(broker_host="broker")) as app:
        with caplog.at_level(logging.INFO):
            result = app.tasks[TASK_NAME].apply(
                args=[101], task_id="synthetic-demo", throw=True
            )
        assert result.result is None
    assert (
        "notification_simulated ticket_id=101 task_id=synthetic-demo worker_pid="
        in caplog.text
    )
    assert "Email sent" not in caplog.text


@pytest.mark.parametrize("value", [True, 0, -1, "101", 2**63, None])
def test_invalid_synthetic_id_never_logs_success(value, caplog):
    with create_celery(JobSettings(broker_host="broker")) as app:
        with pytest.raises(ValueError, match="positive synthetic"):
            app.tasks[TASK_NAME].apply(args=[value], throw=True)
    assert "notification_simulated" not in caplog.text
