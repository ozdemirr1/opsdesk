"""Real HTTP, PostgreSQL, Redis and a separate Celery process with a fake provider."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import select
from tests.integration import test_comments
from tests.integration.test_analysis_api import headers, path
from tests.integration.test_ticket_creation import build_app
from tests.integration.test_ticket_priority import setup_role

from opsdesk.db.models import (
    AnalysisJobRow,
    AnalysisOutboxRow,
    OrganizationMembershipRow,
    TicketRow,
    TicketSuggestionRow,
)
from opsdesk.jobs.config import JobSettings
from opsdesk.jobs.tasks import ANALYSIS_TASK_NAME

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("OPSDESK_RUN_ANALYSIS_DELIVERY") != "1",
        reason="Requires an isolated Redis broker and the guarded data suite",
    ),
]
context = test_comments.context


def run_worker(env, expected):
    with tempfile.TemporaryFile() as log:
        worker = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "opsdesk.jobs.worker:app",
                "worker",
                "--pool=solo",
                "--concurrency=1",
                "--loglevel=INFO",
                "--without-gossip",
                "--without-mingle",
                "--without-heartbeat",
            ],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                if worker.poll() is not None:
                    pytest.fail("Analysis worker exited before processing both jobs")
                trace = os.pread(log.fileno(), 65536, 0).decode(errors="replace")
                if all(line in trace for line in expected):
                    return trace
                time.sleep(0.1)
            pytest.fail("Timed out waiting for analysis outcomes")
        finally:
            if worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait(timeout=5)


def test_authorized_and_revoked_delivery(context):
    factory, data = context
    setup_role(factory, data)
    with factory.begin() as session:
        session.get(OrganizationMembershipRow, data["members"][1]).role = "agent"
    queue = "analysis-test-" + uuid4().hex
    settings = JobSettings()
    assert settings.broker_host in ("127.0.0.1", "broker")
    env = dict(
        os.environ,
        OPSDESK_ENVIRONMENT="test",
        OPSDESK_JOBS_QUEUE=queue,
        OPSDESK_JOBS_ENABLE_ANALYSIS_SIMULATION="1",
    )
    for name in list(env):
        if name.startswith(("OPENAI_", "OPSDESK_DB_")):
            del env[name]
    with TestClient(build_app(factory)) as client:
        receipts = [
            client.post(path(data, i), headers=headers(data, "test-request", i))
            for i in (0, 1)
        ]
        assert all(r.status_code == 202 for r in receipts)
        authorized, revoked = [UUID(r.json()["job_id"]) for r in receipts]
        command = subprocess.run(
            [
                sys.executable,
                "-m",
                "opsdesk.jobs.dispatcher",
                "--analysis",
                "--limit",
                "2",
            ],
            env=env,
            capture_output=True,
            timeout=20,
        )
        assert command.returncode == 0
        assert json.loads(command.stdout)["published"] == 2

        # No consumer is running yet. Inspect the actual transport envelope.
        with Redis(
            host=settings.broker_host, port=settings.broker_port, socket_timeout=3
        ) as broker:
            messages = broker.lrange(queue, 0, -1)
            assert len(messages) == 2
            tasks = {}
            for raw in messages:
                envelope = json.loads(raw)
                args, kwargs, _ = json.loads(base64.b64decode(envelope["body"]))
                assert envelope["headers"]["task"] == ANALYSIS_TASK_NAME
                assert len(args) == 1 and not kwargs
                tasks[UUID(args[0])] = UUID(envelope["headers"]["id"])
            assert set(tasks) == {authorized, revoked}

        with factory.begin() as session:
            assert all(session.get(AnalysisJobRow, j).status == "queued" for j in tasks)
            session.get(OrganizationMembershipRow, data["members"][1]).is_active = False
        trace = run_worker(
            env,
            [
                f"analysis_finished job_id={authorized} task_id={tasks[authorized]} outcome=completed",
                f"analysis_finished job_id={revoked} task_id={tasks[revoked]} outcome=access_denied",
            ],
        )
        calls = [
            trace.count(f"analysis_fake_provider_called task_id={tasks[j]}")
            for j in (authorized, revoked)
        ]
        assert calls == [1, 0]
        assert "Synthetic details" not in trace
        with factory() as reader:
            good = reader.get(AnalysisJobRow, authorized)
            denied = reader.get(AnalysisJobRow, revoked)
            assert good.status == "completed" and good.started_at <= good.completed_at
            assert denied.status == "failed" and denied.error_code == "access_denied"
            assert denied.started_at is None and denied.completed_at is not None
            outbox = reader.scalars(select(AnalysisOutboxRow)).all()
            assert {e.job_id for e in outbox} == set(tasks)
            assert all(
                e.dispatch_state == "published" and e.attempts == 1 for e in outbox
            )
            suggestion = reader.scalars(select(TicketSuggestionRow)).one()
            assert (
                suggestion.job_id == authorized
                and suggestion.review_status == "pending"
            )
            assert (
                suggestion.suggested_priority == "urgent"
                and suggestion.model == "simulated-analysis-v1"
            )
            for ticket_id in data["tickets"][:2]:
                assert reader.get(TicketRow, ticket_id).priority == "medium"
        result = client.get(receipts[0].headers["location"], headers=headers(data))
        assert result.json()["suggestion"]["review_status"] == "pending"
        assert (
            client.get(
                receipts[1].headers["location"], headers=headers(data, user=1)
            ).status_code
            == 404
        )
        print(f"authorized: completed, calls={calls[0]}, suggestions=1, pending")
        print(f"revoked: access_denied, calls={calls[1]}, suggestions=0")
