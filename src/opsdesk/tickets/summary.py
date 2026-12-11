from time import sleep
from typing import Protocol


class SummaryUnavailable(Exception):
    user_message = "Summary is currently unavailable. Please try again later."


class SummaryTemporarilyUnavailable(SummaryUnavailable):
    pass


class SummaryResponseTimeout(SummaryUnavailable):
    user_message = (
        "We did not receive the summary response in time. Please try again shortly."
    )


class SummaryQuotaExceeded(SummaryUnavailable):
    pass


class SummaryProvider(Protocol):
    def summarize(self, ticket_text: str) -> str: ...


class TicketSummaryService:
    def __init__(self, provider: SummaryProvider) -> None:
        self.provider = provider

    def summarize(self, ticket_text: str) -> str:
        try:
            return self.provider.summarize(ticket_text)
        except SummaryTemporarilyUnavailable:
            sleep(0.25)
            return self.provider.summarize(ticket_text)
