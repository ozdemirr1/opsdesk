"""Exercise the Ticket route, dispatcher and a separate Celery worker in CI."""

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from opsdesk.config import Settings
from opsdesk.db.config import IntegrationDatabaseSettings
from opsdesk.db.connection import create_integration_engine
from opsdesk.db.models.notification import NotificationEventRow, NotificationResultRow
from opsdesk.db.session import create_session_factory
from opsdesk.identity.token_config import TokenSettings
from opsdesk.main import create_app


def create_ticket(factory):
    app = create_app(
        settings=Settings(environment="test"),
        session_factory=factory,
        token_settings=TokenSettings(secret=secrets.token_hex(32)),
    )
    credentials = {
        "email": f"worker-{uuid4().hex}@example.com",
        "password": secrets.token_urlsafe(28),
    }
    with TestClient(app) as client:
        client.post("/users", json=credentials).raise_for_status()
        login = client.post("/auth/login", json=credentials)
        login.raise_for_status()
        client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
        org = client.post("/organizations", json={"name": "CI worker smoke"})
        org.raise_for_status()
        org_id = org.json()["organization"]["organization_id"]
        response = client.post(
            f"/organizations/{org_id}/tickets",
            json={"title": "CI worker smoke", "description": "Synthetic notification"},
        )
        assert response.status_code == 201
        return (
            UUID(response.headers["x-request-id"]),
            org_id,
            response.json()["ticket_id"],
        )


def observe_worker(factory, event_id, env, report, offline):
    count = (
        select(func.count())
        .select_from(NotificationResultRow)
        .where(NotificationResultRow.event_id == event_id)
    )
    with factory() as session:
        assert session.scalar(count) == 0
        assert session.get(NotificationEventRow, event_id).dispatch_state == "published"
    report["stage"] = "await_worker_result"
    with tempfile.TemporaryFile() as log:
        worker = None
        try:
            if not offline:
                worker = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "celery",
                        "-A",
                        "opsdesk.jobs.worker:app",
                        "worker",
                        "--pool=prefork",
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
            deadline = time.monotonic() + (3 if offline else 45)
            while time.monotonic() < deadline:
                if worker is not None and worker.poll() is not None:
                    raise RuntimeError("worker exited")
                with factory() as session:
                    report["result_count"] = session.scalar(count)
                size = os.fstat(log.fileno()).st_size
                tail = os.pread(log.fileno(), 32768, max(0, size - 32768)).decode(
                    errors="replace"
                )
                match = re.search(
                    rf"notification_simulated event_id={event_id} task_id=([0-9a-f-]{{36}})\b",
                    tail,
                )
                if report["result_count"] == 1 and match:
                    report["worker_log"] = {
                        "message": "notification_simulated",
                        "event_id": str(event_id),
                        "task_id": str(UUID(match[1])),
                    }
                    return True
                time.sleep(0.25)
            return False
        finally:
            if worker is not None and worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait(timeout=3)


def exercise(report, offline):
    settings = IntegrationDatabaseSettings()
    if settings.username != "opsdesk_product_test_runner":
        raise ValueError("Unexpected test role")
    engine = create_integration_engine(settings)
    factory = create_session_factory(engine)
    env = os.environ.copy()
    for field in ("HOST", "PORT", "DATABASE", "USERNAME", "PASSWORD"):
        env["OPSDESK_DB_" + field] = env["OPSDESK_TEST_DB_" + field]
    env["OPSDESK_JOBS_QUEUE"] = "worker-ci-" + uuid4().hex
    try:
        report["stage"] = "create_ticket"
        request_id, org_id, ticket_id = create_ticket(factory)
        report.update(request_id=str(request_id), ticket_id=ticket_id)
        report["stage"] = "find_pending_event"
        with factory() as session:
            event_id = session.execute(
                select(NotificationEventRow.event_id).where(
                    NotificationEventRow.organization_id == org_id,
                    NotificationEventRow.ticket_id == ticket_id,
                    NotificationEventRow.dispatch_state == "pending",
                )
            ).scalar_one()
        report["event_id"] = str(event_id)
        report["stage"] = "dispatch"
        published = subprocess.run(
            [sys.executable, "-m", "opsdesk.jobs.dispatcher", "--limit", "1"],
            env=env,
            capture_output=True,
            timeout=15,
            check=True,
        )
        assert json.loads(published.stdout)["published"] == 1
        return observe_worker(factory, event_id, env, report, offline)
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--without-worker", action="store_true")
    args = parser.parse_args()
    report = {"status": "failed", "stage": "configure"}
    try:
        if not exercise(report, args.without_worker):
            report["error"] = "completion_timeout"
            return 3
        report.update(stage="completed", status="passed")
        return 0
    except Exception as exc:  # noqa: BLE001 -- report only the class, never credentials.
        report["error"] = type(exc).__name__
        return 1
    finally:
        args.report.write_text(json.dumps(report, indent=2) + "\n")
        print(report["stage"], report["status"], flush=True)


if __name__ == "__main__":
    sys.exit(main())
