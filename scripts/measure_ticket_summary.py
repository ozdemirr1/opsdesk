"""Measure one live Responses API request for the fixed synthetic ticket."""

import json
import sys
from time import perf_counter

from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError, OpenAI
from pydantic import ValidationError

from opsdesk.tickets.openai_summary import OpenAISettings, OpenAISummaryProvider
from opsdesk.tickets.summary import SummaryResponseTimeout, SummaryUnavailable

TICKET = (
    "Title: Blank page after sign-in\n"
    "Description: I signed in twice. Both times the page stayed blank."
)
MODEL = "gpt-5.4-mini"


def measure(provider: OpenAISummaryProvider) -> int:
    record = {
        "case_id": "DEMO-THU-01",
        "model": provider.model,
        "attempts": 1,
        "status": None,
        "duration_ms": None,
        "input_tokens": None,
        "output_tokens": None,
    }
    summary = None
    start = perf_counter()
    try:
        response = provider.request_summary(TICKET)
        record["model"] = response.model
        record["status"] = response.status
        if response.usage is not None:
            record["input_tokens"] = response.usage.input_tokens
            record["output_tokens"] = response.usage.output_tokens
        if response.incomplete_details is not None:
            record["reason"] = response.incomplete_details.reason
        if response.status == "completed":
            try:
                summary = provider.summary_text(response)
            except ValueError:
                record["status"] = "empty_summary"
    except APITimeoutError:
        record["status"] = "timeout"
    except APIConnectionError:
        record["status"] = "connection_error"
    except APIStatusError as error:
        record["status"] = "http_error"
        record["http_status"] = error.status_code
        record["error_code"] = error.code
    except APIError:
        record["status"] = "sdk_error"

    record["duration_ms"] = round((perf_counter() - start) * 1000)
    print(json.dumps(record))
    if summary is None:
        message = (
            SummaryResponseTimeout.user_message
            if record["status"] == "timeout"
            else SummaryUnavailable.user_message
        )
        print(message, file=sys.stderr)
        return 1
    print(summary)
    return 0


def main() -> int:
    try:
        settings = OpenAISettings()
    except ValidationError:
        print(SummaryUnavailable.user_message, file=sys.stderr)
        return 2
    if settings.model != MODEL:
        print(f"This measurement requires OPENAI_MODEL={MODEL}.")
        return 2
    with OpenAI(
        api_key=settings.api_key.get_secret_value(),
        base_url="https://api.openai.com/v1",
        timeout=20.0,
        max_retries=0,
    ) as client:
        return measure(OpenAISummaryProvider(client, settings.model))


if __name__ == "__main__":
    raise SystemExit(main())
