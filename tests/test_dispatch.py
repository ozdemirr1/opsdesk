from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from kombu.exceptions import OperationalError

from opsdesk.jobs.dispatch import (
    DispatchClaim,
    ExhaustedClaim,
    PermanentPublishError,
    TemporaryPublishError,
    dispatch_batch,
)
from opsdesk.jobs.publisher import CeleryNotificationPublisher


@pytest.mark.parametrize("limit", [0, 11, True, "2"])
def test_invalid_batch_limit_does_not_touch_store(limit):
    store = MagicMock()
    with pytest.raises(ValueError):
        dispatch_batch(store, MagicMock(), limit=limit)
    store.claim_next.assert_not_called()


@pytest.mark.parametrize(
    "error, code, retryable, state",
    [
        (None, None, True, "published"),
        (TemporaryPublishError(), "broker_unavailable", True, "pending"),
        (PermanentPublishError(), "publish_error", False, "failed"),
    ],
)
def test_publication_outcomes(error, code, retryable, state):
    store = MagicMock()
    claim = DispatchClaim(uuid4(), uuid4(), 1)
    store.claim_next.side_effect = [claim, None]
    store.finish.return_value = state
    publish = MagicMock(side_effect=error)
    counts = dispatch_batch(store, publish)
    publish.assert_called_once_with(claim.event_id)
    assert counts[state] == 1
    if code is None:
        store.finish.assert_called_once_with(claim)
    elif retryable:
        store.finish.assert_called_once_with(claim, error_code=code)
    else:
        store.finish.assert_called_once_with(claim, error_code=code, retryable=False)


def test_unexpected_publish_failure_leaves_claim_for_expiry():
    store = MagicMock()
    store.claim_next.return_value = DispatchClaim(uuid4(), uuid4(), 1)
    with pytest.raises(RuntimeError):
        dispatch_batch(store, MagicMock(side_effect=RuntimeError("synthetic crash")))
    store.finish.assert_not_called()


def test_exhausted_lease_does_not_publish():
    store = MagicMock()
    store.claim_next.side_effect = [ExhaustedClaim(uuid4()), None]
    publish = MagicMock()
    assert dispatch_batch(store, publish)["failed"] == 1
    publish.assert_not_called()


def test_publish_is_single_attempt_with_only_event_id():
    app = MagicMock()
    connection = app.connection_for_write.return_value.__enter__.return_value
    event = uuid4()
    CeleryNotificationPublisher(app)(event)
    connection.ensure_connection.assert_called_once_with(max_retries=0, timeout=3)
    assert app.send_task.call_args.kwargs == dict(
        args=[str(event)], connection=connection, retry=False, ignore_result=True
    )


@pytest.mark.parametrize(
    "error, expected",
    [
        (OperationalError("secret-marker"), TemporaryPublishError),
        (OSError("secret-marker"), TemporaryPublishError),
        (ValueError("secret-marker"), PermanentPublishError),
    ],
)
def test_publish_failure_redacts_transport_details(error, expected):
    app = MagicMock()
    app.send_task.side_effect = error
    with pytest.raises(expected) as caught:
        CeleryNotificationPublisher(app)(uuid4())
    assert "secret-marker" not in str(caught.value)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--limit", "11"],
        ["--replay-event", str(uuid4())],
        ["--expected-replay-count", "0"],
    ],
)
def test_cli_rejects_invalid_commands_before_database(monkeypatch, arguments):
    from opsdesk.jobs import dispatcher

    engine = MagicMock()
    monkeypatch.setattr(dispatcher, "create_database_engine", engine)
    monkeypatch.setattr("sys.argv", ["dispatcher", *arguments])
    with pytest.raises(SystemExit) as caught:
        dispatcher.main()
    assert caught.value.code == 2
    engine.assert_not_called()


@pytest.mark.parametrize("mode", ["status", "failed", "replay", "error"])
def test_operator_commands_need_no_broker_and_close_engine(monkeypatch, capsys, mode):
    from opsdesk.jobs import dispatcher

    event = str(uuid4())
    engine, store = MagicMock(), MagicMock()
    store.status.return_value = {"state": "pending"}
    store.list_failed.return_value = []
    args = ["--list-failed"] if mode == "failed" else ["--status-event", event]
    if mode == "replay":
        args = ["--replay-event", event, "--expected-replay-count", "0"]
    if mode == "error":
        store.status.side_effect = RuntimeError("secret-marker")
    monkeypatch.setattr("sys.argv", ["dispatcher", *args])
    monkeypatch.setattr(dispatcher, "DatabaseSettings", lambda: object())
    monkeypatch.setattr(dispatcher, "create_database_engine", lambda _: engine)
    monkeypatch.setattr(dispatcher, "create_session_factory", lambda _: object())
    monkeypatch.setattr(dispatcher, "NotificationDispatchStore", lambda _: store)
    assert dispatcher.main() == (1 if mode == "error" else 0)
    assert "secret-marker" not in capsys.readouterr().out
    engine.dispose.assert_called_once()
    if mode == "replay":
        store.replay.assert_called_once()
