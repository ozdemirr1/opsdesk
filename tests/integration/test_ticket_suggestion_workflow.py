"""Exercise the Responses SDK and the guarded PostgreSQL database together."""

import json
from contextlib import nullcontext
from uuid import uuid4

import httpx2
import pytest
from openai import OpenAI
from sqlalchemy import event, select
from tests.integration import test_comments
from tests.integration.test_ticket_suggestion_service import service

from opsdesk.db.models import (
    OrganizationMembershipRow,
    TicketRow,
    TicketSuggestionRow,
    UserRow,
)
from opsdesk.db.repositories.ticket_priority import ticket_value
from opsdesk.db.session import session_scope
from opsdesk.tickets.openai_suggestion import OpenAISuggestionProvider
from opsdesk.tickets.priority import PriorityPermissionError, PriorityStateError
from opsdesk.tickets.services import TicketOrganizationAccessDeniedError
from opsdesk.tickets.suggestion import SuggestionInvalidOutput, SuggestionRefused
from opsdesk.tickets.suggestion_workflow import generate_pending_suggestion

pytestmark = pytest.mark.integration
context = test_comments.context


class PostFlushFailure(RuntimeError):
    pass


@pytest.fixture
def workspace(context, review):
    factory, data = context
    with session_scope(factory) as session:
        members = [session.get(OrganizationMembershipRow, i) for i in data["members"]]
        members[0].role = "agent"
        members[2].role = "admin"
        inactive = UserRow(
            email="inactive-admin@example.com", password_hash="synthetic"
        )
        session.add(inactive)
        session.flush()
        session.add(
            OrganizationMembershipRow(
                user_id=inactive.user_id,
                organization_id=data["orgs"][0],
                role="admin",
                is_active=False,
            )
        )
        active, closed, beta = [session.get(TicketRow, i) for i in data["tickets"]]
        active.requester_membership_id = members[1].membership_id
        active.title = "Reply errors"
        active.description = (
            "I cannot send replies. Other agents may also be affected."
            if review
            else "Our entire team cannot reply and has no alternative channel."
        )
        closed.status, closed.priority = "closed", "low"
        beta.priority = "high"
        beta.title = "Managing tags"
        beta.description = "How can I rename a tag? All ticket operations work."
        session.commit()
        actors = dict(
            zip(("agent", "customer", "outsider"), data["users"], strict=True)
        )
        actors["inactive"] = inactive.user_id
        tickets = [ticket_value(row) for row in (active, closed, beta)]
    return factory, actors, tickets


def sdk_reply(priority, review):
    if priority == "refusal":
        content = {"type": "refusal", "refusal": "Synthetic refusal"}
    else:
        if priority == "low":
            summary = "The user asks how to rename a tag."
        elif review:
            summary = "The user cannot reply. The impact on colleagues is unclear."
        else:
            summary = "The entire team cannot reply and has no alternative channel."
        payload = dict(
            summary=summary,
            category="ticket_management",
            priority=priority,
            reason="The user requests guidance."
            if priority == "low"
            else "Replying is blocked.",
            needs_human_review=review,
        )
        content = dict(type="output_text", text=json.dumps(payload), annotations=[])
    return {
        "id": "resp_test",
        "object": "response",
        "created_at": 1,
        "model": "test-snapshot",
        "status": "completed",
        "usage": {
            "input_tokens": 80,
            "output_tokens": 32,
            "total_tokens": 112,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
        "output": [
            {
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [content],
            }
        ],
    }


@pytest.mark.parametrize(
    "actor,index,priority,review,error,calls",
    [
        pytest.param("agent", 0, "urgent", False, None, 1, id="A-pending-urgent"),
        pytest.param("agent", 0, "high", True, None, 1, id="B-pending-review"),
        pytest.param(
            "agent",
            0,
            "super_urgent",
            False,
            SuggestionInvalidOutput,
            1,
            id="C-invalid",
        ),
        pytest.param(
            "customer", 0, "high", False, PriorityPermissionError, 0, id="D-requester"
        ),
        pytest.param(
            "outsider",
            0,
            "urgent",
            False,
            TicketOrganizationAccessDeniedError,
            0,
            id="E-cross-org",
        ),
        pytest.param(
            "inactive",
            0,
            "medium",
            False,
            TicketOrganizationAccessDeniedError,
            0,
            id="F-inactive",
        ),
        pytest.param("agent", 1, "medium", False, PriorityStateError, 0, id="G-closed"),
        pytest.param(
            "agent", 0, "refusal", False, SuggestionRefused, 1, id="H-refusal"
        ),
        pytest.param("agent", 0, "urgent", False, PostFlushFailure, 1, id="I-rollback"),
        pytest.param("outsider", 2, "low", False, None, 1, id="J-other-org-admin"),
    ],
)
def test_suggestion_workflow(workspace, actor, index, priority, review, error, calls):
    factory, actors, tickets = workspace
    ticket = tickets[index]
    job_id = uuid4()
    scope = dict(
        actor_user_id=actors[actor],
        organization_id=ticket.organization_id,
        ticket_id=ticket.ticket_id,
    )
    requests = []
    flushed = []
    with session_scope(factory) as writer:

        def handle(request):
            assert not writer.in_transaction()
            body = json.loads(request.content)
            requests.append(body["input"])
            assert body["store"] is False
            return httpx2.Response(200, json=sdk_reply(priority, review))

        @event.listens_for(writer, "after_flush")
        def track_insert(session, _):
            flushed.extend(
                row.job_id
                for row in session.new
                if isinstance(row, TicketSuggestionRow)
            )

        if error is PostFlushFailure:

            @event.listens_for(writer, "before_commit")
            def fail_after_insert(session):
                if flushed:
                    with session.no_autoflush:
                        assert (
                            session.scalar(select(TicketSuggestionRow.job_id)) == job_id
                        )
                    raise PostFlushFailure

        with OpenAI(
            api_key="unused-test-value",
            base_url="https://unit-test.invalid/v1",
            max_retries=0,
            http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
        ) as client:
            provider = OpenAISuggestionProvider(client, "test-model")
            with pytest.raises(error) if error else nullcontext():
                saved = generate_pending_suggestion(
                    service=service(writer),
                    provider=provider,
                    prompt_version="v1",
                    job_id=job_id,
                    **scope,
                )
        assert not writer.in_transaction()
        assert (
            requests
            == [f"Title: {ticket.title}\nDescription: {ticket.description}"] * calls
        )
        assert flushed == ([job_id] if error in (None, PostFlushFailure) else [])

        # Inspect durable state before closing the writer can hide a missed rollback.
        with session_scope(factory) as reader:
            assert [
                ticket_value(reader.get(TicketRow, t.ticket_id)) for t in tickets
            ] == tickets
            rows = list(reader.scalars(select(TicketSuggestionRow)))
            assert len(rows) == int(error is None)
            print(
                f"mock_calls={len(requests)} flushed={len(flushed)} saved={len(rows)} "
                f"ticket={ticket.priority} "
                f"outcome={error.__name__ if error else rows[0].review_status}"
            )
            if error is not None:
                return
            row = rows[0]
            assert row.suggestion_id == saved.suggestion_id > 0
            assert row.job_id == job_id
            assert (row.organization_id, row.ticket_id) == (
                ticket.organization_id,
                ticket.ticket_id,
            )
            assert (row.original_priority, row.suggested_priority) == (
                ticket.priority,
                priority,
            )
            assert row.review_status == "pending" and row.needs_human_review is review
            assert row.reviewer_membership_id is row.reviewed_at is None
            assert row.created_at.tzinfo is not None
            assert (row.model, row.prompt_version) == ("test-snapshot", "v1")
            assert (row.input_tokens, row.output_tokens) == (80, 32)
            assert row.duration_ms >= 0
            print(
                f"org_id={row.organization_id} ticket_id={row.ticket_id} "
                f"suggested={row.suggested_priority} needs_review={row.needs_human_review}"
            )
            expected = json.loads(
                sdk_reply(priority, review)["output"][0]["content"][0]["text"]
            )
            assert row.summary == expected["summary"]
            assert row.category == expected["category"]
            assert row.reason == expected["reason"]

        with session_scope(factory) as reader:
            lookup = service(reader).get_for_ticket
            assert lookup(**scope, suggestion_id=saved.suggestion_id) == saved
            foreign = actors["agent" if index == 2 else "outsider"]
            assert (
                lookup(
                    **(scope | {"actor_user_id": foreign}),
                    suggestion_id=saved.suggestion_id,
                )
                is None
            )
