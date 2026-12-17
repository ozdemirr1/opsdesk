import json

import httpx2
import pytest
from openai import OpenAI
from pydantic import ValidationError

from opsdesk.tickets.openai_suggestion import open_suggestion_provider
from opsdesk.tickets.suggestion import TicketSuggestion

TICKET = "The Open view is empty. I see records after clearing the filter."
REPLY = {
    "summary": "  Records reappear when the Open filter is cleared.  ",
    "category": "ticket_management",
    "priority": "medium",
    "reason": "It is unclear whether any records are open.",
    "needs_human_review": True,
}


@pytest.fixture
def exchange(monkeypatch):
    requests = []
    response = {
        "id": "resp_test",
        "object": "response",
        "created_at": 1,
        "model": "test-model",
        "status": "completed",
        "output": [
            {
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {
                        "type": "output_text",
                        "text": json.dumps(REPLY),
                        "annotations": [],
                    }
                ],
            }
        ],
    }

    def handle(request):
        requests.append(request)
        return httpx2.Response(200, json=response)

    def offline_client(**settings):
        assert settings["max_retries"] == 0
        assert settings["timeout"] == 20.0
        return OpenAI(
            **settings,
            base_url="https://unit-test.invalid/v1",
            http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
        )

    monkeypatch.setenv("OPENAI_API_KEY", "unused-test-value")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setattr("opsdesk.tickets.openai_suggestion.OpenAI", offline_client)
    return requests, response


def test_sends_strict_schema_and_returns_validated_suggestion(exchange):
    requests, _ = exchange
    with open_suggestion_provider() as provider:
        result = provider.suggest(TICKET)

    assert isinstance(result, TicketSuggestion)
    assert result.model_dump() == dict(REPLY, summary=REPLY["summary"].strip())
    (request,) = requests
    assert request.method == "POST"
    assert request.url.path == "/v1/responses"
    body = json.loads(request.content)
    assert body["input"] == TICKET
    assert TICKET not in body["instructions"]
    assert body["model"] == "test-model"
    assert body["store"] is False
    assert body["max_output_tokens"] == 1024
    format_spec = body["text"]["format"]
    assert format_spec["type"] == "json_schema"
    assert format_spec["strict"] is True
    schema = format_spec["schema"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"]) == set(REPLY)
    assert set(schema["properties"]["priority"]["enum"]) == {
        "low",
        "medium",
        "high",
        "urgent",
    }
    assert set(schema["properties"]["category"]["enum"]) == {
        "authentication",
        "account_preferences",
        "notifications",
        "ticket_management",
    }


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("priority", "super_urgent", "literal_error"),
        ("reason", "   ", "string_too_short"),
    ],
)
def test_sdk_rejects_invalid_suggestion(exchange, field, value, code):
    _, response = exchange
    response["output"][0]["content"][0]["text"] = json.dumps({**REPLY, field: value})
    with (
        open_suggestion_provider() as provider,
        pytest.raises(ValidationError) as error,
    ):
        provider.suggest(TICKET)
    (issue,) = error.value.errors(include_input=False)
    assert issue["loc"] == (field,)
    assert issue["type"] == code


@pytest.mark.parametrize("status", ["completed", "incomplete"])
def test_requires_completed_response_and_parsed_output(exchange, status):
    _, response = exchange
    response["status"] = status
    if status == "completed":
        response["output"] = []
    with (
        open_suggestion_provider() as provider,
        pytest.raises(ValueError, match="No completed ticket suggestion"),
    ):
        provider.suggest(TICKET)
