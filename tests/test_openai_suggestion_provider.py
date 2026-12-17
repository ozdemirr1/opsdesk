import json

import httpx2
import pytest
from openai import OpenAI

from opsdesk.tickets.openai_suggestion import open_suggestion_provider
from opsdesk.tickets.suggestion import (
    SuggestionError,
    SuggestionIncomplete,
    SuggestionInvalidOutput,
    SuggestionRefused,
    SuggestionTokenLimitExceeded,
    TicketSuggestion,
)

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


def assert_failure(exchange, expected_error):
    requests, _ = exchange
    with (
        open_suggestion_provider() as provider,
        pytest.raises(SuggestionError) as error,
    ):
        provider.suggest(TICKET)

    # Token exhaustion is also an incomplete response. Check the precise outcome.
    assert type(error.value) is expected_error
    assert len(requests) == 1
    assert str(error.value) == error.value.user_message
    assert "Review the ticket manually" in error.value.user_message
    assert TICKET not in str(error.value)
    assert "private detail" not in str(error.value)


@pytest.mark.parametrize("include_text", [False, True])
def test_refusal_blocks_even_a_valid_suggestion(exchange, include_text):
    _, response = exchange
    content = response["output"][0]["content"]
    if not include_text:
        content.clear()
    content.append({"type": "refusal", "refusal": "private detail"})
    assert_failure(exchange, SuggestionRefused)


@pytest.mark.parametrize(
    ("reason", "expected_error"),
    [
        ("max_output_tokens", SuggestionTokenLimitExceeded),
        ("content_filter", SuggestionIncomplete),
        (None, SuggestionIncomplete),
    ],
)
@pytest.mark.parametrize("truncated", [False, True], ids=["valid-json", "cut-json"])
def test_stop_reason_takes_precedence_over_json(
    exchange, reason, expected_error, truncated
):
    _, response = exchange
    response["status"] = "incomplete"
    if reason is not None:
        response["incomplete_details"] = {"reason": reason}
    if truncated:
        response["output"][0]["content"][0]["text"] = '{"summary":"private detail'
    assert_failure(exchange, expected_error)


@pytest.mark.parametrize(
    "text",
    [
        json.dumps(dict(REPLY, priority="super_urgent")),
        json.dumps(dict(REPLY, reason="   ")),
        '{"summary":"private detail',
    ],
    ids=["invalid-priority", "blank-reason", "malformed-json"],
)
def test_completed_output_must_pass_validation(exchange, text):
    _, response = exchange
    response["output"][0]["content"][0]["text"] = text
    assert_failure(exchange, SuggestionInvalidOutput)


def test_completed_response_requires_output(exchange):
    _, response = exchange
    response["output"] = []
    assert_failure(exchange, SuggestionInvalidOutput)


def test_incomplete_message_cannot_supply_a_suggestion(exchange):
    _, response = exchange
    response["output"][0]["status"] = "incomplete"
    assert_failure(exchange, SuggestionIncomplete)


def test_multiple_final_suggestions_are_ambiguous(exchange):
    _, response = exchange
    content = response["output"][0]["content"]
    content.append(content[0].copy())
    assert_failure(exchange, SuggestionInvalidOutput)


def test_only_final_answer_is_validated(exchange):
    _, response = exchange
    final = response["output"][0]
    final["phase"] = "final_answer"
    commentary = dict(
        final,
        id="msg_progress",
        phase="commentary",
        content=[{"type": "output_text", "text": "Working", "annotations": []}],
    )
    response["output"].insert(0, commentary)
    with open_suggestion_provider() as provider:
        result = provider.suggest(TICKET)
    assert result.needs_human_review is True
    assert result.priority == "medium"
