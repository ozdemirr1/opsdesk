import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from opsdesk.tickets.suggestion import TicketSuggestion

CASES = Path(__file__).resolve().parents[1] / "evals/ticket_summaries/v1.json"
CANDIDATE = {
    "summary": "The Open view is empty. Clearing the filter brings records back.",
    "category": "ticket_management",
    "priority": "medium",
    "reason": "The scope and the presence of open records are unknown.",
    "needs_human_review": True,
}


@pytest.mark.parametrize("field", CANDIDATE)
def test_each_field_is_required(field):
    payload = CANDIDATE.copy()
    del payload[field]
    with pytest.raises(ValidationError) as error:
        TicketSuggestion.model_validate(payload)
    (issue,) = error.value.errors(include_input=False)
    assert issue["loc"] == (field,)
    assert issue["type"] == "missing"


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("category", "ticket_filtering", "literal_error"),
        ("priority", "super_urgent", "literal_error"),
        ("summary", "x" * 501, "string_too_long"),
        ("reason", "x" * 301, "string_too_long"),
        ("summary", "   ", "string_too_short"),
        ("reason", "   ", "string_too_short"),
        ("needs_human_review", "true", "bool_type"),
        ("confidence", 0.99, "extra_forbidden"),
        ("ticket_id", 123, "extra_forbidden"),
        ("organization_id", 456, "extra_forbidden"),
        ("status", "accepted", "extra_forbidden"),
    ],
)
def test_invalid_suggestion_field(field, value, code):
    payload = {**CANDIDATE, field: value}
    with pytest.raises(ValidationError) as error:
        TicketSuggestion.model_validate_json(json.dumps(payload))
    (issue,) = error.value.errors(include_input=False)
    assert issue["loc"] == (field,)
    assert issue["type"] == code
    assert "input_value=" not in str(error.value)


def test_text_limits_apply_after_trimming():
    payload = dict(CANDIDATE, summary=" " + "s" * 500, reason="r" * 300 + " ")
    result = TicketSuggestion.model_validate(payload)
    assert result.summary == "s" * 500
    assert result.reason == "r" * 300


def test_tr002_allowed_priority_can_disagree_with_the_label():
    cases = json.loads(CASES.read_text())
    case = next(item for item in cases if item["id"] == "TR-002")
    assert case["expected_priority"] == "medium"
    baseline = TicketSuggestion.model_validate_json(json.dumps(CANDIDATE))
    assert baseline.category == case["expected_category"]
    assert baseline.priority == case["expected_priority"]
    assert baseline.needs_human_review is case["needs_human_review"]

    changed = dict(CANDIDATE, priority="urgent")
    unsupported = TicketSuggestion.model_validate_json(json.dumps(changed))
    assert unsupported.priority == "urgent"
    assert unsupported.priority != case["expected_priority"]
