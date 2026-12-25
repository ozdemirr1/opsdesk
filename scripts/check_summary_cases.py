"""Validate synthetic summary cases and their supporting quotes."""

import argparse
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

DEFAULT_CASES = Path(__file__).resolve().parents[1] / "evals/ticket_summaries/v1.json"
V2_CASES = DEFAULT_CASES.with_name("v2.json")
V2_DEVELOPMENT_IDS = frozenset(
    f"{language}-{number:03d}" for language in ("TR", "EN") for number in range(1, 13)
)
V2_HELD_OUT_IDS = frozenset(
    {"TR-013", "EN-013", "EN-014", "TR-014", "EN-015", "TR-015"}
)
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


def load_v2_development_cases(path: Path = V2_CASES) -> list[SummaryCase]:
    """Validate the frozen split before selecting examples for prompt comparisons."""
    cases = load_cases(path)
    held_out = {case.id for case in cases if case.split == "held-out"}
    if held_out != V2_HELD_OUT_IDS:
        raise ValueError("Unexpected v2 held-out IDs")
    selected = [case for case in cases if case.split == "development"]
    if {case.id for case in selected} != V2_DEVELOPMENT_IDS:
        raise ValueError("Unexpected v2 development IDs")
    return selected


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, nargs="?")
    parser.add_argument(
        "--v2-development-ids",
        action="store_true",
        help="Check the v2 split and print only development IDs, one per line.",
    )
    args = parser.parse_args()
    try:
        if args.v2_development_ids:
            selected = load_v2_development_cases(args.path or V2_CASES)
            for case in selected:
                print(case.id)
            return 0
        cases = load_cases(args.path or DEFAULT_CASES)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    count = sum(len(case.expected_facts) for case in cases)
    print(f"Validated {len(cases)} cases and {count} source quotations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
