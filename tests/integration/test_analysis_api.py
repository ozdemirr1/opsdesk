"""HTTP admission against the real guarded PostgreSQL schema, without a broker."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from queue import Queue
from threading import Event
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from tests.integration import test_comments
from tests.integration.test_ticket_creation import (
    bearer_headers,
    build_app,
    wait_for_database_blocker,
)
from tests.integration.test_ticket_priority import setup_role

from opsdesk.db.models import (
    AnalysisJobRow as Job,
)
from opsdesk.db.models import (
    AnalysisOutboxRow as Outbox,
)
from opsdesk.db.models import (
    OrganizationMembershipRow as Membership,
)
from opsdesk.db.models import (
    OrganizationRow,
    TicketSuggestionRow,
)
from opsdesk.db.repositories.analysis import (
    SqlAlchemyAnalysisJobRepository as Repository,
)
from opsdesk.db.repositories.tickets import SqlAlchemyTicketTransaction
from opsdesk.tickets.analysis import AnalysisJobService
from opsdesk.tickets.analysis_router import get_analysis_service

pytestmark = pytest.mark.integration
context = test_comments.context


def path(data, i=0):
    return (
        f"/organizations/{data['orgs'][0]}/tickets/{data['tickets'][i]}/analysis-jobs"
    )


def headers(data, key="ABC", user=0):
    return {**bearer_headers(data["users"][user]), "Idempotency-Key": key}


def counts(factory):
    with factory() as reader:
        return tuple(
            reader.scalar(select(func.count()).select_from(model))
            for model in (Job, Outbox)
        )


def test_before_response_and_after_restart(context):
    factory, data = context
    setup_role(factory, data)
    app = build_app(factory)
    observed = []

    @app.middleware("http")
    async def inspect_before_send(request, call_next):
        response = await call_next(request)
        with factory() as reader:
            job, event = reader.execute(
                select(Job, Outbox).join(Outbox, Outbox.job_id == Job.job_id)
            ).one()
            observed.append(
                (
                    response.status_code,
                    str(job.job_id),
                    job.status,
                    event.dispatch_state,
                )
            )
            assert job.requested_by_membership_id == data["members"][0]
            assert job.user_id == data["users"][0]
        return response

    with TestClient(app) as client:
        first = client.post(path(data), headers=headers(data))
    receipt = first.json()
    assert set(receipt) == {
        "job_id",
        "organization_id",
        "ticket_id",
        "created_at",
        "status",
    }
    assert observed == [(202, receipt["job_id"], "queued", "pending")]
    location = first.headers["location"]
    assert location == path(data) + "/" + receipt["job_id"]
    with TestClient(build_app(factory)) as client:
        repeat = client.post(path(data), headers=headers(data))
        assert repeat.status_code == 202 and repeat.json() == receipt
        assert first.headers["x-request-id"] != repeat.headers["x-request-id"]
        result = client.get(location, headers=bearer_headers(data["users"][0]))
        assert result.json() == dict(
            receipt, started_at=None, completed_at=None, suggestion=None, error=None
        )
        for wrong in [
            path(data, 1) + "/" + receipt["job_id"],
            path(data) + "/" + str(uuid4()),
        ]:
            assert (
                client.get(wrong, headers=bearer_headers(data["users"][0])).status_code
                == 404
            )
        conflict = client.post(path(data, 1), headers=headers(data))
        assert conflict.status_code == 409 and receipt["job_id"] not in conflict.text
    assert counts(factory) == (1, 1)


def test_auth_validation_and_denials(context):
    factory, data = context
    with TestClient(build_app(factory)) as client:
        assert (
            client.post(path(data), headers={"Idempotency-Key": "abc"}).status_code
            == 401
        )
        assert client.post(path(data), headers=headers(data)).status_code == 403
        assert client.post(path(data, 1), headers=headers(data)).status_code == 404
        setup_role(factory, data)
        assert client.post(path(data, 2), headers=headers(data)).status_code == 404
        assert client.post(path(data), headers=headers(data, user=2)).status_code == 403
        for h in (
            bearer_headers(data["users"][0]),
            headers(data, "a" * 129),
            headers(data, "a b"),
            [*headers(data).items(), ("idempotency-key", "second")],
        ):
            response = client.post(path(data), headers=h)
            assert (
                response.status_code == 422
                and response.json()["error"]["code"] == "validation_error"
            )
        assert (
            client.post(
                path(data), headers=headers(data), json={"user_id": 4}
            ).status_code
            == 422
        )
        assert (
            client.post(path(data) + "?ticket_id=2", headers=headers(data)).status_code
            == 422
        )
        with factory.begin() as s:
            s.get(OrganizationRow, data["orgs"][0]).is_active = False
        response = client.post(path(data), headers=headers(data))
        assert (
            response.status_code == 403
            and response.json()["error"]["code"] == "organization_suspended"
        )
    assert counts(factory) == (0, 0)


@pytest.mark.parametrize("change", ["deactivate", "demote"])
def test_access_checked_before_replay_and_read(context, change):
    factory, data = context
    setup_role(factory, data, "admin", "in_progress")
    with TestClient(build_app(factory)) as client:
        first = client.post(path(data), headers=headers(data))
        assert first.status_code == 202
        setup_role(factory, data, "admin", "closed")
        assert client.post(path(data), headers=headers(data)).json() == first.json()
        assert client.post(path(data), headers=headers(data, "new")).status_code == 409
        with factory.begin() as s:
            m = s.get(Membership, data["members"][0])
            if change == "demote":
                m.role = "customer"
            else:
                m.is_active = False
        assert client.post(path(data), headers=headers(data)).status_code == 403
        assert (
            client.get(first.headers["location"], headers=headers(data)).status_code
            == 404
        )
    assert counts(factory) == (1, 1)


@pytest.mark.parametrize("state", ["running", "completed", "failed"])
def test_read_current_job_and_review(context, state):
    factory, data = context
    setup_role(factory, data, "owner")
    with TestClient(build_app(factory)) as client:
        first = client.post(path(data), headers=headers(data))
        with factory.begin() as s:
            job = s.get(Job, UUID(first.json()["job_id"]))
            job.status = state
            job.started_at = job.created_at
            if state != "running":
                job.completed_at = job.created_at
            if state == "failed":
                job.error_code = "suggestion_refused"
            if state == "completed":
                s.add(
                    TicketSuggestionRow(
                        job_id=job.job_id,
                        organization_id=job.organization_id,
                        ticket_id=job.ticket_id,
                        summary="Synthetic outage",
                        category="ticket_management",
                        suggested_priority="urgent",
                        original_priority="medium",
                        reason="Agents blocked",
                        needs_human_review=False,
                        model="test",
                        prompt_version="v1",
                        duration_ms=10,
                    )
                )
        repeat = client.post(path(data), headers=headers(data))
        assert repeat.status_code == (202 if state == "running" else 200)
        assert repeat.json()["status"] == state
        result = client.get(first.headers["location"], headers=headers(data))
        assert result.status_code == 200 and result.json()["status"] == state
        if state == "completed":
            assert result.json()["suggestion"]["review_status"] == "pending"
            with factory.begin() as s:
                s.execute(
                    update(TicketSuggestionRow).values(
                        review_status="rejected",
                        reviewer_membership_id=data["members"][0],
                        reviewed_at=func.statement_timestamp(),
                    )
                )
            second = client.get(first.headers["location"], headers=headers(data))
            assert second.json()["suggestion"]["review_status"] == "rejected"
        else:
            assert result.json()["suggestion"] is None
        if state == "failed":
            assert result.json()["error"]["code"] == "suggestion_refused"
        else:
            assert result.json()["error"] is None
    assert counts(factory) == (1, 1)


def test_rolling_quotas_and_replay(context):
    factory, data = context
    setup_role(factory, data)
    with factory.begin() as s:
        s.get(Membership, data["members"][1]).role = "admin"
    app = build_app(factory)
    app.state.analysis_user_hourly_limit = 1
    app.state.analysis_org_hourly_limit = 2
    with TestClient(app) as client:
        for i, key, expected in [
            (0, "ABC", 202),
            (0, "ABC", 202),
            (0, "DEF", 429),
            (1, "XYZ", 202),
            (1, "KLM", 429),
            (0, "ABC", 202),
        ]:
            response = client.post(path(data), headers=headers(data, key, i))
            assert response.status_code == expected
        assert client.post(path(data, 1), headers=headers(data)).status_code == 409
        assert counts(factory) == (2, 2)
        with factory.begin() as s:
            s.execute(
                update(Job).values(
                    created_at=func.statement_timestamp() - timedelta(hours=2)
                )
            )
        assert client.post(path(data), headers=headers(data, "DEF")).status_code == 202
    assert counts(factory) == (3, 3)


def test_conflict_target_returns_none_without_a_second_outbox(context):
    factory, data = context
    setup_role(factory, data)
    kwargs = dict(
        organization_id=data["orgs"][0],
        ticket_id=data["tickets"][0],
        user_id=data["users"][0],
        requested_by_membership_id=data["members"][0],
        idempotency_key="ABC",
    )
    with factory.begin() as s:
        repo = Repository(s)
        job = repo.create_job_with_outbox(**kwargs)
        assert repo.create_job_with_outbox(**kwargs) is None
        assert s.scalar(select(Job.job_id)) == job.job_id
    assert counts(factory) == (1, 1)


def test_error_after_both_flushes_leaves_no_job(context, monkeypatch):
    factory, data = context
    setup_role(factory, data)
    stage = Repository.create_job_with_outbox
    seen = []

    def fail(self, **kwargs):
        stage(self, **kwargs)
        seen.append(counts(factory))
        raise RuntimeError("controlled failure")

    monkeypatch.setattr(Repository, "create_job_with_outbox", fail)
    with TestClient(build_app(factory)) as client:
        response = client.post(path(data), headers=headers(data))
        assert response.status_code == 500 and "controlled failure" not in response.text
    assert seen == [(0, 0)] and counts(factory) == (0, 0)


@pytest.mark.parametrize("duplicate", [True, False])
def test_competing_http_requests_wait_for_organization(context, duplicate):
    factory, data = context
    setup_role(factory, data)
    with factory.begin() as s:
        s.get(Membership, data["members"][1]).role = "admin"
    entered, release = Event(), Event()
    pids = Queue()
    app = build_app(factory)

    class PausedRepository(Repository):
        def create_job_with_outbox(self, **kwargs):
            result = super().create_job_with_outbox(**kwargs)
            entered.set()
            assert release.wait(10)
            return result

    def observed():
        with factory() as session:
            pids.put(session.scalar(text("SELECT pg_backend_pid()")))
            yield AnalysisJobService(
                PausedRepository(session),
                SqlAlchemyTicketTransaction(session),
                user_limit=5,
                org_limit=1,
            )

    app.dependency_overrides[get_analysis_service] = observed
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(client.post, path(data), headers=headers(data))
        try:
            assert entered.wait(5)
            blocker = pids.get(timeout=5)
            b = pool.submit(
                client.post,
                path(data, 0 if duplicate else 1),
                headers=headers(data) if duplicate else headers(data, "XYZ", 1),
            )
            wait_for_database_blocker(
                factory, worker_pid=pids.get(timeout=5), expected_blocker_pid=blocker
            )
        finally:
            release.set()
        first, second = a.result(timeout=5), b.result(timeout=5)
        assert first.status_code == 202
        assert second.status_code == (202 if duplicate else 429)
        if duplicate:
            assert first.json() == second.json()
    assert counts(factory) == (1, 1)
