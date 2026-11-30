import logging

import pytest
from billiard.exceptions import SoftTimeLimitExceeded
from celery.exceptions import Retry

from opsdesk.jobs.app import create_celery
from opsdesk.jobs.config import JobSettings
from opsdesk.jobs.lab_tasks import LAB_TASK
from opsdesk.jobs.retry import (
    PermanentNotificationError,
    TemporaryNotificationError,
    retry_delay,
)


def test_lab_not_registered_by_default():
    with create_celery(JobSettings(broker_host="broker")) as app:
        assert LAB_TASK not in app.tasks


def test_production_rejects_lab_opt_in(monkeypatch):
    monkeypatch.setenv("OPSDESK_ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="forbidden"):
        create_celery(JobSettings(broker_host="broker", enable_lab_tasks=True))


@pytest.mark.parametrize("used,cap", [(0, 1), (1, 2), (2, 4)])
def test_jitter_bounds(used, cap):
    for _ in range(30):
        assert 0 <= retry_delay(used) <= cap


@pytest.mark.parametrize("used", [-1, 3, True])
def test_invalid_retry_budget(used):
    with pytest.raises(ValueError):
        retry_delay(used)


@pytest.fixture
def task():
    with create_celery(JobSettings(broker_host="broker", enable_lab_tasks=True)) as app:
        yield app.tasks[LAB_TASK]


@pytest.mark.parametrize("used", [0, 1, 2])
def test_transient_failure_schedules_bounded_retry(task, used):
    task.push_request(
        id="synthetic", retries=used, called_directly=False, is_eager=True
    )
    try:
        with pytest.raises(Retry) as caught:
            task.run("exhausted")
        assert 0 <= caught.value.when <= 2**used
        assert isinstance(caught.value.exc, TemporaryNotificationError)
    finally:
        task.pop_request()


def test_exhausted_does_not_schedule_retry(task, caplog):
    task.push_request(id="synthetic", retries=3)
    try:
        with pytest.raises(TemporaryNotificationError):
            task.run("exhausted")
        assert "lab_exhausted" in caplog.text
    finally:
        task.pop_request()


@pytest.mark.parametrize("scenario", ["permanent", "unknown"])
def test_permanent_failure_is_not_retry(task, scenario):
    with pytest.raises(PermanentNotificationError):
        task.run(scenario)


def test_third_attempt_succeeds(task, caplog):
    task.push_request(id="synthetic", retries=2)
    try:
        with caplog.at_level(logging.INFO):
            task.run("eventual_success")
        assert "notification_simulated task_id=synthetic attempt=3" in caplog.text
    finally:
        task.pop_request()


def test_soft_timeout_is_not_retried(task, monkeypatch):
    def timed_out(_):
        raise SoftTimeLimitExceeded()

    monkeypatch.setattr("opsdesk.jobs.lab_tasks.time.sleep", timed_out)
    with pytest.raises(SoftTimeLimitExceeded):
        task.run("soft_timeout")
