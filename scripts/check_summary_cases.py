"""Validate synthetic summary cases and their supporting quotes."""

import argparse
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

DEFAULT_CASES = Path(__file__).resolve().parents[1] / "evals/ticket_summaries/v1.json"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SourceFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fact: Text
    evidence: Text


class SummaryCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Text
    language: Literal["en", "tr"]
    split: Literal["development", "held-out"]
    scenario: Literal[
        "routine", "critical", "ambiguous", "long", "misleading", "language"
    ]
    ticket_text: Text
    expected_priority: Literal["low", "medium", "high", "urgent"]
    expected_category: Text
    needs_human_review: bool
    expected_facts: list[SourceFact] = Field(min_length=1)
    unsupported_claim: Text
    priority_reason: Text
    follow_up: Text | None = None


def load_cases(path: Path) -> list[SummaryCase]:
    schema = TypeAdapter(Annotated[list[SummaryCase], Field(min_length=1)])
    cases = schema.validate_json(path.read_bytes())
    seen = set()
    for case in cases:
        if case.id in seen:
            raise ValueError(f"Duplicate case ID: {case.id}")
        seen.add(case.id)
        for item in case.expected_facts:
            if item.evidence not in case.ticket_text:
                raise ValueError(f"{case.id}: evidence is missing from the ticket")
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, nargs="?", default=DEFAULT_CASES)
    args = parser.parse_args()
    try:
        cases = load_cases(args.path)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    count = sum(len(case.expected_facts) for case in cases)
    print(f"Validated {len(cases)} cases and {count} source quotations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
