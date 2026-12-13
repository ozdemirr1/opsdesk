from opsdesk.tickets.summary import TicketSummaryService


class FakeSummaryProvider:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls: list[str] = []

    def summarize(self, ticket_text: str) -> str:
        self.calls.append(ticket_text)
        return self.reply


def test_fake_summary_provider_records_calls_in_order():
    provider = FakeSummaryProvider("Fixed summary.")

    provider.summarize("First ticket")
    result = provider.summarize("Second ticket")

    assert provider.calls == ["First ticket", "Second ticket"]
    assert result == "Fixed summary."


def test_service_forwards_ticket_text_and_returns_provider_reply(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    ticket_text = "The page stayed blank after both sign-in attempts."
    provider = FakeSummaryProvider("Alternative summary.")
    service = TicketSummaryService(provider)

    result = service.summarize(ticket_text)

    assert provider.calls == [ticket_text]
    assert result == provider.reply
