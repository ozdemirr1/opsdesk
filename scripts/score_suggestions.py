"""Score validated predictions on labeled synthetic tickets."""

from typing import get_args

from opsdesk.tickets.models import TicketPriority
from opsdesk.tickets.suggestion import TicketSuggestion


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def evaluate_priority(
    results: list[dict[str, str | None]],
) -> dict[str, int | float | None]:
    """A missing prediction still counts toward accuracy and urgent recall."""
    priorities = get_args(TicketPriority)
    for result in results:
        if result["expected"] not in priorities:
            raise ValueError("Invalid expected priority")
        if result["actual"] is not None and result["actual"] not in priorities:
            raise ValueError("Invalid predicted priority")

    total = len(results)
    valid_responses = sum(result["actual"] is not None for result in results)
    correct = sum(result["expected"] == result["actual"] for result in results)
    true_positive = sum(
        result["expected"] == "urgent" and result["actual"] == "urgent"
        for result in results
    )
    false_positive = sum(
        result["expected"] != "urgent" and result["actual"] == "urgent"
        for result in results
    )
    false_negative = sum(
        result["expected"] == "urgent" and result["actual"] != "urgent"
        for result in results
    )

    return {
        "total": total,
        "valid_responses": valid_responses,
        "failed_responses": total - valid_responses,
        "correct": correct,
        "coverage": ratio(valid_responses, total),
        "accuracy": ratio(correct, total),
        "true_positive": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "urgent_precision": ratio(true_positive, true_positive + false_positive),
        "urgent_recall": ratio(true_positive, true_positive + false_negative),
    }


def labels(suggestion: TicketSuggestion | None) -> dict:
    if suggestion is None:
        return dict(priority=None, category=None, needs_human_review=None)
    return suggestion.model_dump(include={"priority", "category", "needs_human_review"})


def score_run(rows: list[dict]) -> dict:
    priority = evaluate_priority(
        [
            {
                "expected": row["expected"]["priority"],
                "actual": row["actual"]["priority"],
            }
            for row in rows
        ]
    )
    scores = {"priority": priority}
    for field in ("category", "needs_human_review"):
        correct = sum(row["expected"][field] == row["actual"][field] for row in rows)
        scores[field] = {"correct": correct, "accuracy": ratio(correct, len(rows))}
    return scores


def compare_fields(pairs: list[dict]) -> dict:
    """Preserve individual differences even when the aggregate scores tie."""
    changes = {}
    for field in ("priority", "category", "needs_human_review"):
        diff = {"improved": [], "regressed": [], "changed_still_wrong": []}
        for pair in pairs:
            old, new = (pair[v]["actual"][field] for v in ("v1", "v2"))
            if old == new:
                continue
            expected = pair["expected"][field]
            if new == expected:
                key = "improved"
            elif old == expected:
                key = "regressed"
            else:
                key = "changed_still_wrong"
            diff[key].append(pair["id"])
        changes[field] = diff
    return changes
