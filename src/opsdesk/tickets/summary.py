from typing import Protocol


class SummaryProvider(Protocol):
    def summarize(self, ticket_text: str) -> str: ...


class TicketSummaryService:
    def __init__(self, provider: SummaryProvider) -> None:
        self.provider = provider

    def summarize(self, ticket_text: str) -> str:
        return self.provider.summarize(ticket_text)
