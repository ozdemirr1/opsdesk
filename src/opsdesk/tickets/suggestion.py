from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.tickets.models import TicketPriority

TicketCategory = Literal[
    "authentication",
    "account_preferences",
    "notifications",
    "ticket_management",
]


class TicketSuggestion(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        revalidate_instances="always",
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )

    summary: str = Field(min_length=1, max_length=500)
    category: TicketCategory
    priority: TicketPriority
    reason: str = Field(min_length=1, max_length=300)
    needs_human_review: bool


class SuggestionError(ValueError):
    user_message = "No suggestion is available. Review the ticket manually."

    def __init__(self) -> None:
        super().__init__(self.user_message)


class SuggestionRefused(SuggestionError):
    user_message = "The model declined the request. Review the ticket manually."


class SuggestionIncomplete(SuggestionError):
    user_message = "The response was incomplete. Review the ticket manually."


class SuggestionTokenLimitExceeded(SuggestionIncomplete):
    user_message = "The response reached its output limit. Review the ticket manually."


class SuggestionInvalidOutput(SuggestionError):
    user_message = "The suggestion failed validation. Review the ticket manually."
