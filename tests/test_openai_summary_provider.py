import json
from unittest.mock import patch

import httpx2
import pytest
from openai import OpenAI
from pydantic import ValidationError

from opsdesk.tickets.openai_summary import OpenAISummaryProvider, open_summary_provider
from opsdesk.tickets.summary import TicketSummaryService


def summary_response(status: str, reply: str) -> httpx2.Response:
    details = {"reason": "max_output_tokens"} if status == "incomplete" else None
    return httpx2.Response(
        200,
        json={
            "id": "resp_test",
            "object": "response",
            "created_at": 1,
            "model": "test-model",
            "status": status,
            "incomplete_details": details,
            "output": [
                {
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "status": status,
                    "content": [
                        {"type": "output_text", "text": reply, "annotations": []}
                    ],
                }
            ],
        },
    )


def test_service_sends_summary_request_and_returns_text():
    ticket = "The page stayed blank after sign-in."
    reply = "Synthetic summary."
    requests = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return summary_response("completed", "  Synthetic summary.  ")

    with OpenAI(
        api_key="unused-test-value",
        base_url="https://unit-test.invalid/v1",
        http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
    ) as client:
        service = TicketSummaryService(OpenAISummaryProvider(client, "test-model"))
        assert service.summarize(ticket) == reply

    (request,) = requests
    assert request.method == "POST"
    assert request.url.path == "/v1/responses"
    assert json.loads(request.content) == {
        "model": "test-model",
        "instructions": (
            "Summarize the ticket in a single Turkish sentence "
            "based only on the reported facts."
        ),
        "input": ticket,
        "max_output_tokens": 64,
        "store": False,
    }


@pytest.mark.parametrize(
    ("status", "reply"),
    [("incomplete", "The page stayed"), ("completed", "   ")],
)
def test_provider_rejects_unusable_summary(status, reply):
    transport = httpx2.MockTransport(lambda request: summary_response(status, reply))
    with OpenAI(
        api_key="unused-test-value",
        base_url="https://unit-test.invalid/v1",
        http_client=httpx2.Client(transport=transport),
    ) as client:
        provider = OpenAISummaryProvider(client, "test-model")
        with pytest.raises(
            ValueError, match=r"^Incomplete or empty summary response\.$"
        ):
            provider.summarize("The page stayed blank after sign-in.")


@pytest.mark.parametrize(
    ("missing_env", "field"),
    [("OPENAI_API_KEY", "api_key"), ("OPENAI_MODEL", "model")],
)
@pytest.mark.parametrize("empty", [False, True], ids=["unset", "empty-string"])
def test_required_setting_fails_before_client_creation(
    monkeypatch, missing_env, field, empty
):
    monkeypatch.setenv("OPENAI_API_KEY", "unused-test-value")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    if empty:
        monkeypatch.setenv(missing_env, "")
    else:
        monkeypatch.delenv(missing_env)

    with patch("opsdesk.tickets.openai_summary.OpenAI") as create_client:
        with pytest.raises(ValidationError) as error, open_summary_provider():
            pytest.fail("Unexpected provider creation")
        create_client.assert_not_called()

    assert [item["loc"] for item in error.value.errors(include_input=False)] == [
        (field,)
    ]
    assert "unused-test-value" not in str(error.value)


def test_provider_reads_environment_settings_on_creation(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused-test-value")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")

    with patch("opsdesk.tickets.openai_summary.OpenAI") as create_client:
        with open_summary_provider() as provider:
            create_client.assert_called_once_with(api_key="unused-test-value")
            assert provider.client is create_client.return_value.__enter__.return_value
            assert provider.model == "test-model"
        create_client.return_value.__exit__.assert_called_once()
