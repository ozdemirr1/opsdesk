"""Compare two prompts on the fixed development split. Default to a local preview."""

import argparse
import json
import sys
from collections import Counter
from math import ceil
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter

from check_summary_cases import V2_DEVELOPMENT_IDS, load_v2_development_cases
from openai import APIError, APIStatusError, OpenAI
from pydantic import ValidationError
from score_suggestions import compare_fields, labels, score_run

from opsdesk.tickets.openai_suggestion import INSTRUCTIONS, OpenAISuggestionProvider
from opsdesk.tickets.openai_summary import OpenAISettings
from opsdesk.tickets.suggestion import (
    SuggestionIncomplete,
    SuggestionInvalidOutput,
    SuggestionRefused,
    SuggestionTokenLimitExceeded,
    TicketSuggestion,
)

REVIEW_IDS = frozenset({"TR-010", "EN-005", "EN-011", "EN-012"})
RESULTS = Path(__file__).resolve().parents[1] / ".eval-results"
PROMPTS = {
    "v1": INSTRUCTIONS,
    "v2": INSTRUCTIONS
    + (
        " Focus on the current request. Separate resolved history, observed failures "
        "and hypothetical actions. Keep quoted UI labels in the original language. "
        "Use low for informational or cosmetic requests, medium for degraded work "
        "with a practical alternative, high for a serious block with limited scope, "
        "and urgent for a critical workflow halted without a viable alternative. "
        "Judge impact from evidence, ignoring demands for particular labels."
    ),
}


def predict(provider, text: str, *, review=False) -> dict:
    start = perf_counter()
    record = dict(model=None, input_tokens=None, output_tokens=None, cached_tokens=None)
    suggestion = None
    try:
        response = provider.request_suggestion(text)
        record["model"] = response.model
        usage = response.usage
        if usage is not None:
            record.update(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cached_tokens=getattr(
                    usage.input_tokens_details, "cached_tokens", None
                ),
            )
        suggestion = TicketSuggestion.model_validate(
            provider.parse_suggestion(response)
        )
        status = "valid"
        if review:
            record["review"] = suggestion.model_dump(include={"summary", "reason"})
    except SuggestionRefused:
        status = "refused"
    except SuggestionTokenLimitExceeded:
        status = "token_limit"
    except SuggestionIncomplete:
        status = "incomplete"
    except SuggestionInvalidOutput, ValidationError:
        status = "invalid"
    except APIStatusError as exc:
        record["http_status"] = exc.status_code
        status = "api_error"
    except APIError:
        status = "api_error"
    return dict(
        record,
        status=status,
        actual=labels(suggestion),
        duration_ms=round((perf_counter() - start) * 1000),
    )


def measurements(rows):
    durations = sorted(row["duration_ms"] for row in rows)
    report = {
        "mean_ms": round(sum(durations) / len(durations), 1),
        "p95_ms": durations[ceil(0.95 * len(durations)) - 1],
        "returned_models": sorted({r["model"] for r in rows if r["model"]}),
    }
    for field in ("input_tokens", "output_tokens", "cached_tokens"):
        known = [r[field] for r in rows if r[field] is not None]
        report[field] = sum(known) if known else None
        report[field + "_missing"] = len(rows) - len(known)
    return report


class ComparisonStopped(Exception):
    """Stop an invalid live configuration without exposing response bodies."""


def compare(providers, cases, *, directory=None) -> dict:
    if (
        len(cases) != len(V2_DEVELOPMENT_IDS)
        or {c.id for c in cases} != V2_DEVELOPMENT_IDS
        or any(c.split != "development" for c in cases)
    ):
        raise ValueError("Expected the complete development split")
    pairs = []
    for index, case in enumerate(cases, start=1):
        expected = dict(
            priority=case.expected_priority,
            category=case.expected_category,
            needs_human_review=case.needs_human_review,
        )
        pair = {"id": case.id, "scenario": case.scenario, "expected": expected}
        for version in PROMPTS:
            row = predict(
                providers[version],
                case.ticket_text,
                review=directory is not None and case.id in REVIEW_IDS,
            )
            if directory is not None:
                with (directory / "attempts.jsonl").open("a", encoding="utf-8") as log:
                    print(
                        json.dumps(
                            dict(id=case.id, prompt=version, **row), ensure_ascii=False
                        ),
                        file=log,
                    )
                row.pop("review", None)
            if row.get("http_status") in {400, 401, 402, 403, 404, 429}:
                raise ComparisonStopped(
                    f"Stopped at {case.id} {version} (HTTP {row['http_status']})."
                )
            pair[version] = row
        pairs.append(pair)
        if directory is not None:
            print(
                f"[{index}/{len(cases)}] {case.id} v1={pair['v1']['status']} v2={pair['v2']['status']}",
                file=sys.stderr,
                flush=True,
            )

    scores = {}
    for version in PROMPTS:
        rows = [dict(expected=p["expected"], **p[version]) for p in pairs]
        scores[version] = {
            **score_run(rows),
            "measurements": measurements(rows),
            "outcomes": dict(Counter(r["status"] for r in rows)),
            "routine_predicted_urgent": [
                p["id"]
                for p in pairs
                if p["scenario"] == "routine"
                and p[version]["actual"]["priority"] == "urgent"
            ],
        }
    return {"scores": scores, "changes": compare_fields(pairs), "cases": pairs}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send paid requests.")
    parser.add_argument(
        "--max-calls", type=int, help="Explicit request budget for a live comparison."
    )
    parser.add_argument(
        "--save-local",
        action="store_true",
        help="Save synthetic run evidence and four review pairs in a private directory.",
    )
    args = parser.parse_args()
    cases = load_v2_development_cases()
    calls = len(cases) * len(PROMPTS)
    plan = {
        "dataset": "v2",
        "split": "development",
        "prompts": list(PROMPTS),
        "cases_per_prompt": len(cases),
        "planned_calls": calls,
        "expected_urgent_per_prompt": sum(
            c.expected_priority == "urgent" for c in cases
        ),
    }
    if not args.live:
        print(json.dumps(dict(plan, mode="preview", api_calls=0), indent=2))
        return 0
    if args.max_calls is None or args.max_calls < calls:
        parser.error(f"Comparison requires a budget of at least {calls} calls.")
    try:
        settings = OpenAISettings()
    except ValidationError:
        parser.error("Configure OPENAI_MODEL and OPENAI_API_KEY locally.")
    directory = None
    if args.save_local:
        RESULTS.mkdir(mode=0o700, exist_ok=True)
        directory = Path(mkdtemp(prefix="development-", dir=RESULTS))
        print(f"Local run: {directory.name}", file=sys.stderr, flush=True)
    with OpenAI(
        api_key=settings.api_key.get_secret_value(),
        base_url="https://api.openai.com/v1",
        max_retries=0,
        timeout=20.0,
    ) as client:
        providers = {
            name: OpenAISuggestionProvider(client, settings.model, instructions=prompt)
            for name, prompt in PROMPTS.items()
        }
        try:
            report = compare(providers, cases, directory=directory)
        except ComparisonStopped as error:
            parser.exit(
                1,
                f"{error} Comparison incomplete. Check settings before another run.\n",
            )
    result = dict(plan, mode="live", model=settings.model, **report)
    if directory is not None:
        (directory / "report.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        result.pop("cases")
        result["local_run"] = directory.name
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
