from uuid import uuid4

import pytest

from opsdesk.jobs import analysis_simulation
from opsdesk.jobs.app import create_celery
from opsdesk.jobs.config import JobSettings
from opsdesk.jobs.tasks import ANALYSIS_TASK_NAME


def settings(enabled=True):
    return JobSettings(broker_host="127.0.0.1", enable_analysis_simulation=enabled)


def test_normal_worker_excludes_analysis_task(monkeypatch):
    monkeypatch.setenv("OPSDESK_ENVIRONMENT", "test")
    with create_celery(settings()) as app:
        assert ANALYSIS_TASK_NAME in app.tasks
    with create_celery(settings(False)) as app:
        assert ANALYSIS_TASK_NAME not in app.tasks


@pytest.mark.parametrize("environment", ["production", "development"])
def test_simulation_requires_test_environment(monkeypatch, environment):
    monkeypatch.setenv("OPSDESK_ENVIRONMENT", environment)
    with pytest.raises(ValueError, match="test environment"):
        create_celery(settings())
    with pytest.raises(ValueError, match="disabled"):
        analysis_simulation.simulation_engine()


def test_task_checks_uuid_and_hides_errors(monkeypatch):
    def fail():
        raise RuntimeError("Synthetic private details")

    monkeypatch.setenv("OPSDESK_ENVIRONMENT", "test")
    monkeypatch.setattr(analysis_simulation, "simulation_engine", fail)
    with create_celery(settings()) as app:
        task = app.tasks[ANALYSIS_TASK_NAME]
        assert task.max_retries == 0
        for value in (None, True, 0, "not an id", {"job_id": str(uuid4())}):
            with pytest.raises(ValueError, match="A job UUID is required"):
                task.run(value)
        with pytest.raises(
            RuntimeError, match="^Analysis worker failed; details withheld$"
        ):
            task.run(str(uuid4()))
