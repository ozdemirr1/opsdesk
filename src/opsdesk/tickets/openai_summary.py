from collections.abc import Iterator
from contextlib import contextmanager

from openai import APITimeoutError, InternalServerError, OpenAI, RateLimitError
from openai.types.responses import Response
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from opsdesk.tickets.summary import (
    SummaryQuotaExceeded,
    SummaryResponseTimeout,
    SummaryTemporarilyUnavailable,
)


class OpenAISettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPENAI_",
        hide_input_in_errors=True,
        env_ignore_empty=True,
    )

    api_key: SecretStr
    model: str


class OpenAISummaryProvider:
    def __init__(self, client: OpenAI, model: str) -> None:
        self.client = client
        self.model = model

    def summarize(self, ticket_text: str) -> str:
        try:
            response = self.request_summary(ticket_text)
        except InternalServerError as exc:
            if exc.status_code == 503:
                raise SummaryTemporarilyUnavailable(
                    "Summary provider is temporarily unavailable."
                ) from exc
            raise
        except APITimeoutError as exc:
            raise SummaryResponseTimeout("Summary request timed out.") from exc
        except RateLimitError as exc:
            if exc.code == "insufficient_quota":
                raise SummaryQuotaExceeded("Summary provider quota exceeded.") from exc
            raise
        return self.summary_text(response)

    def request_summary(self, ticket_text: str) -> Response:
        return self.client.responses.create(
            model=self.model,
            instructions=(
                "Summarize the ticket in a single Turkish sentence "
                "based only on the reported facts."
            ),
            input=ticket_text,
            max_output_tokens=64,
            store=False,
        )

    @staticmethod
    def summary_text(response: Response) -> str:
        summary = (response.output_text or "").strip()
        if response.status != "completed" or not summary:
            raise ValueError("Incomplete or empty summary response.")
        return summary


@contextmanager
def open_summary_provider() -> Iterator[OpenAISummaryProvider]:
    settings = OpenAISettings()
    with OpenAI(api_key=settings.api_key.get_secret_value(), max_retries=0) as client:
        yield OpenAISummaryProvider(client, settings.model)
