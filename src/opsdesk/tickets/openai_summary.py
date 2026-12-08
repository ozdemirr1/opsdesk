from collections.abc import Iterator
from contextlib import contextmanager

from openai import OpenAI
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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
        response = self.client.responses.create(
            model=self.model,
            instructions=(
                "Summarize the ticket in a single Turkish sentence "
                "based only on the reported facts."
            ),
            input=ticket_text,
            max_output_tokens=64,
            store=False,
        )
        summary = (response.output_text or "").strip()
        if response.status != "completed" or not summary:
            raise ValueError("Incomplete or empty summary response.")
        return summary


@contextmanager
def open_summary_provider() -> Iterator[OpenAISummaryProvider]:
    settings = OpenAISettings()
    with OpenAI(api_key=settings.api_key.get_secret_value()) as client:
        yield OpenAISummaryProvider(client, settings.model)
