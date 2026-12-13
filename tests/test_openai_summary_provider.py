import json
import runpy
from pathlib import Path
from unittest.mock import patch

import httpx2
import pytest
from openai import APITimeoutError, InternalServerError, OpenAI, RateLimitError
from pydantic import ValidationError

from opsdesk.tickets.openai_summary import OpenAISummaryProvider, open_summary_provider
from opsdesk.tickets.summary import (
    SummaryQuotaExceeded,
    SummaryResponseTimeout,
    SummaryTemporarilyUnavailable,
    TicketSummaryService,
)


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
            create_client.assert_called_once_with(
                api_key="unused-test-value", max_retries=0
            )
            assert provider.client is create_client.return_value.__enter__.return_value
            assert provider.model == "test-model"
        create_client.return_value.__exit__.assert_called_once()


@pytest.mark.parametrize(
    "outcome", ["completed", "incomplete", "timeout", "quota", "unavailable"]
)
def test_measurement_cli_reports_one_synthetic_attempt(monkeypatch, capsys, outcome):
    requests = []
    ticket = (
        "Title: Blank page after sign-in\n"
        "Description: I signed in twice. Both times the page stayed blank."
    )

    def handle(request):
        requests.append(request)
        payload = json.loads(request.content)
        assert payload["input"] == ticket
        assert payload["max_output_tokens"] == 64
        assert payload["store"] is False
        assert b"DEMO-THU-01" not in request.content
        if outcome == "timeout":
            raise httpx2.ReadTimeout("Simulated timeout", request=request)
        if outcome in ("quota", "unavailable"):
            status, code = (
                (429, "insufficient_quota")
                if outcome == "quota"
                else (503, "unavailable")
            )
            return httpx2.Response(
                status, json={"error": {"code": code, "message": "Internal detail"}}
            )
        body = summary_response(outcome, "Synthetic summary.").json()
        body["usage"] = {"input_tokens": 11, "output_tokens": 4, "total_tokens": 15}
        return httpx2.Response(200, json=body)

    def offline_client(**settings):
        assert settings["max_retries"] == 0
        assert settings["timeout"] == 20.0
        return OpenAI(
            **settings,
            http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
        )

    monkeypatch.setenv("OPENAI_MODEL", "gpt-5.4-mini")
    monkeypatch.setenv("OPENAI_API_KEY", "unused-test-value")
    monkeypatch.setattr("openai.OpenAI", offline_client)
    script = (
        Path(__file__).resolve().parents[1] / "scripts" / "measure_ticket_summary.py"
    )
    exit_code = runpy.run_path(str(script))["main"]()

    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    record = json.loads(lines[0])
    assert record["attempts"] == len(requests) == 1
    assert record["case_id"] == "DEMO-THU-01"
    assert record["status"] == (
        "http_error" if outcome in ("quota", "unavailable") else outcome
    )
    assert record["duration_ms"] >= 0
    assert record["input_tokens"] == (
        11 if outcome in ("completed", "incomplete") else None
    )
    assert record["output_tokens"] == (
        4 if outcome in ("completed", "incomplete") else None
    )
    assert "unused-test-value" not in lines[0]
    assert "page stayed blank" not in lines[0]
    if outcome == "incomplete":
        assert record["reason"] == "max_output_tokens"
    assert lines[1:] == (["Synthetic summary."] if outcome == "completed" else [])
    assert exit_code == (0 if outcome == "completed" else 1)
    if outcome == "completed":
        assert captured.err == ""
    elif outcome == "timeout":
        assert (
            captured.err.strip()
            == "We did not receive the summary response in time. Please try again shortly."
        )
    else:
        assert (
            captured.err.strip()
            == "Summary is currently unavailable. Please try again later."
        )


def test_service_retries_once_after_503_and_returns_summary():
    requests = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx2.Response(503, json={"error": {"message": "Temporary outage"}})
        return summary_response("completed", "Recovered summary.")

    with OpenAI(
        api_key="unused-test-value",
        base_url="https://unit-test.invalid/v1",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
    ) as client:
        service = TicketSummaryService(OpenAISummaryProvider(client, "test-model"))
        result = service.summarize("Synthetic ticket.")

    assert result == "Recovered summary."
    assert len(requests) == 2


@pytest.mark.parametrize(
    ("status", "expected_error"),
    [(503, SummaryTemporarilyUnavailable), (500, InternalServerError)],
)
def test_adapter_classifies_unavailable_response(status, expected_error):
    def handle(request):
        return httpx2.Response(status, json={"error": {"message": "Synthetic error"}})

    with OpenAI(
        api_key="unused-test-value",
        base_url="https://unit-test.invalid/v1",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
    ) as client:
        provider = OpenAISummaryProvider(client, "test-model")
        with pytest.raises(expected_error) as error:
            provider.summarize("Synthetic ticket.")

    sdk_error = error.value.__cause__ if status == 503 else error.value
    assert isinstance(sdk_error, InternalServerError)
    assert sdk_error.status_code == status


def test_service_stops_after_second_503():
    inputs = []

    def handle(request):
        inputs.append(json.loads(request.content)["input"])
        return httpx2.Response(503, json={"error": {"message": "Temporary outage"}})

    with OpenAI(
        api_key="unused-test-value",
        base_url="https://unit-test.invalid/v1",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
    ) as client:
        service = TicketSummaryService(OpenAISummaryProvider(client, "test-model"))
        with pytest.raises(SummaryTemporarilyUnavailable) as error:
            service.summarize("Synthetic ticket.")

    assert inputs == ["Synthetic ticket.", "Synthetic ticket."]
    assert isinstance(error.value.__cause__, InternalServerError)
    assert error.value.__cause__.status_code == 503
    assert (
        error.value.user_message
        == "Summary is currently unavailable. Please try again later."
    )


@pytest.mark.parametrize(
    ("scenario", "expected_error"),
    [
        ("read_timeout", SummaryResponseTimeout),
        ("insufficient_quota", SummaryQuotaExceeded),
        ("rate_limit_exceeded", RateLimitError),
    ],
)
def test_service_stops_after_timeout_or_429(scenario, expected_error):
    requests = []

    def handle(request):
        requests.append(request)
        if scenario == "read_timeout":
            raise httpx2.ReadTimeout("Synthetic timeout", request=request)
        return httpx2.Response(
            429, json={"error": {"code": scenario, "message": "Synthetic limit"}}
        )

    with OpenAI(
        api_key="unused-test-value",
        base_url="https://unit-test.invalid/v1",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
    ) as client:
        service = TicketSummaryService(OpenAISummaryProvider(client, "test-model"))
        with pytest.raises(expected_error) as error:
            service.summarize("Synthetic ticket.")

    assert len(requests) == 1
    if scenario == "read_timeout":
        assert isinstance(error.value.__cause__, APITimeoutError)
        assert (
            error.value.user_message
            == "We did not receive the summary response in time. Please try again shortly."
        )
    elif scenario == "insufficient_quota":
        assert isinstance(error.value.__cause__, RateLimitError)
        assert (
            error.value.user_message
            == "Summary is currently unavailable. Please try again later."
        )
        assert error.value.__cause__.code == scenario
    else:
        assert error.value.code == scenario


def test_measurement_reports_safe_message_for_missing_configuration(
    monkeypatch, capsys
):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_MODEL", "gpt-5.4-mini")
    script = (
        Path(__file__).resolve().parents[1] / "scripts" / "measure_ticket_summary.py"
    )
    with patch("openai.OpenAI") as client:
        assert runpy.run_path(str(script))["main"]() == 2
        client.assert_not_called()
    captured = capsys.readouterr()
    assert (
        captured.err.strip()
        == "Summary is currently unavailable. Please try again later."
    )
    assert captured.out == ""
