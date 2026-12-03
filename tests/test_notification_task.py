from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from opsdesk.jobs.app import create_celery
from opsdesk.jobs.config import JobSettings
from opsdesk.jobs.notifications import parse_event_id
from opsdesk.jobs.tasks import DURABLE_TASK_NAME


@pytest.mark.parametrize("value", [None, 1, {}, "not-a-uuid", ""])
def test_invalid_event_id(value):
    with pytest.raises(ValueError, match="UUID"):
        parse_event_id(value)


@pytest.mark.parametrize("outcome", [True, False, "error"])
def test_task_committed_result_and_safe_failure(monkeypatch, caplog, outcome):
    from opsdesk.db import config, connection, session
    from opsdesk.jobs import notifications

    engine = MagicMock()
    monkeypatch.setattr(config, "DatabaseSettings", lambda: object())
    monkeypatch.setattr(connection, "create_database_engine", lambda _: engine)
    monkeypatch.setattr(session, "create_session_factory", lambda _: "factory")
    identity = uuid4()

    def process(factory, event):
        assert factory == "factory" and event == identity
        if outcome == "error":
            raise OperationalError("private-sql", {}, Exception("secret-marker"))
        return outcome

    monkeypatch.setattr(notifications, "process_notification", process)
    app = create_celery(JobSettings(broker_host="localhost"))
    with caplog.at_level("INFO"):
        if outcome == "error":
            with pytest.raises(RuntimeError) as error:
                app.tasks[DURABLE_TASK_NAME].run(str(identity))
            assert "secret-marker" not in str(error.value)
            assert "notification_simulated" not in caplog.text
        else:
            app.tasks[DURABLE_TASK_NAME].run(str(identity))
            assert (
                "notification_simulated" if outcome else "notification_duplicate"
            ) in caplog.text
    engine.dispose.assert_called_once()
