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
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )

    summary: str = Field(min_length=1, max_length=500)
    category: TicketCategory
    priority: TicketPriority
    reason: str = Field(min_length=1, max_length=300)
    needs_human_review: bool
