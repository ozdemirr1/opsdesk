import importlib
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import httpx2
import pytest
from openai import APITimeoutError, OpenAI

from opsdesk.tickets.suggestion import (
    SuggestionIncomplete,
    SuggestionInvalidOutput,
    SuggestionRefused,
    SuggestionTokenLimitExceeded,
)

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return importlib.import_module("evaluate_suggestions")


@pytest.fixture
def evaluate(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return importlib.import_module("score_suggestions").evaluate_priority


def test_priority_exercise(evaluate):
    expected = ["low", "medium", "urgent", "high", "urgent", "low", "urgent", "medium"]
    actual = ["low", "medium", "urgent", "urgent", "high", None, "urgent", "low"]
    rows = [dict(expected=e, actual=a) for e, a in zip(expected, actual, strict=True)]
    assert evaluate(rows) == dict(
        total=8,
        valid_responses=7,
        failed_responses=1,
        correct=4,
        coverage=7 / 8,
        accuracy=4 / 8,
        true_positive=2,
        false_positive=1,
        false_negative=1,
        urgent_precision=2 / 3,
        urgent_recall=2 / 3,
    )


@pytest.mark.parametrize(
    "pairs,ratios",
    [
        ([], (None, None, None, None)),
        ([("low", "low"), ("medium", "medium")], (1, 1, None, None)),
        ([("urgent", None), ("urgent", None)], (0, 0, None, 0)),
        ([("low", "urgent")], (1, 0, 0, None)),
    ],
)
def test_denominators(evaluate, pairs, ratios):
    metrics = evaluate([dict(expected=e, actual=a) for e, a in pairs])
    assert (
        tuple(
            metrics[k]
            for k in ("coverage", "accuracy", "urgent_precision", "urgent_recall")
        )
        == ratios
    )


@pytest.mark.parametrize("expected,actual", [(None, None), ("urgent", "super_urgent")])
def test_invalid_labels_cannot_count_as_valid(evaluate, expected, actual):
    with pytest.raises(ValueError):
        evaluate([dict(expected=expected, actual=actual)])


@pytest.mark.parametrize(
    "error,status",
    [
        (SuggestionTokenLimitExceeded(), "token_limit"),
        (SuggestionIncomplete(), "incomplete"),
        (SuggestionInvalidOutput(), "invalid"),
        (SuggestionRefused(), "refused"),
        (
            APITimeoutError(
                request=httpx2.Request("POST", "https://unit-test.invalid")
            ),
            "api_error",
        ),
    ],
)
def test_failure_outcomes(runner, error, status):
    provider = Mock()
    provider.request_suggestion.side_effect = error
    result = runner.predict(provider, "synthetic")
    assert result["status"] == status
    assert all(value is None for value in result["actual"].values())


def test_preview_and_low_budget_never_create_a_client(runner, monkeypatch, capsys):
    client = Mock()
    monkeypatch.setattr(runner, "OpenAI", client)
    monkeypatch.setattr(sys, "argv", ["evaluate_suggestions.py"])
    assert runner.main() == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["api_calls"] == 0
    assert plan["cases_per_prompt"] == 24
    assert plan["planned_calls"] == 48
    assert plan["expected_urgent_per_prompt"] == 6
    for budget in ([], ["--max-calls", "47"]):
        monkeypatch.setattr(sys, "argv", ["evaluate_suggestions.py", "--live", *budget])
        with pytest.raises(SystemExit) as exc:
            runner.main()
        assert exc.value.code == 2
    client.assert_not_called()


@pytest.mark.parametrize("save", [False, True])
def test_paired_requests_with_offline_sdk(runner, monkeypatch, capsys, tmp_path, save):
    monkeypatch.setattr(runner, "RESULTS", tmp_path)
    cases = runner.load_v2_development_cases()
    by_text = {c.ticket_text: c.id for c in cases}
    requests = []

    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        case_id = by_text[body["input"]]
        second = body["instructions"] == runner.PROMPTS["v2"]
        # Script one fix and one regression. Both runs have equal priority accuracy.
        priority = "low"
        if case_id == "EN-001" and second:
            priority = "urgent"
        if case_id == "TR-001" and second:
            priority = "urgent"
        if case_id == "EN-011":
            priority = "super_urgent"
        result = dict(
            summary="Synthetic summary.",
            reason="Synthetic reason.",
            priority=priority,
            category="notifications",
            needs_human_review=False,
        )
        return httpx2.Response(
            200,
            json={
                "id": "resp_test",
                "object": "response",
                "created_at": 1,
                "model": "test-model",
                "usage": {
                    "input_tokens": 90,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 10,
                    "output_tokens_details": {"reasoning_tokens": 0},
                    "total_tokens": 100,
                }
                if case_id != "TR-001"
                else None,
                "status": "completed",
                "output": [
                    {
                        "id": "msg_test",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(result),
                                "annotations": [],
                            }
                        ],
                    }
                ],
            },
        )

    def offline(**settings):
        assert settings["max_retries"] == 0
        settings["base_url"] = "https://unit-test.invalid/v1"
        return OpenAI(
            **settings,
            http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
        )

    monkeypatch.setattr(runner, "OpenAI", offline)
    monkeypatch.setenv("OPENAI_API_KEY", "unused-test-value")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setattr(
        sys,
        "argv",
        ["evaluate_suggestions.py", "--live", "--max-calls", "48"]
        + (["--save-local"] if save else []),
    )
    assert runner.main() == 0
    raw = capsys.readouterr().out
    assert "unused-test-value" not in raw and "Synthetic summary" not in raw
    report = json.loads(raw)
    if save:
        folder = tmp_path / report["local_run"]
        assert "cases" not in report
        assert len(json.loads((folder / "report.json").read_text())["cases"]) == 24
        saved = (folder / "attempts.jsonl").read_text()
        assert "unused-test-value" not in saved and cases[0].ticket_text not in saved
        attempts = [json.loads(line) for line in saved.splitlines()]
        assert len(attempts) == 48
        assert {(row["id"], row["prompt"]) for row in attempts if "review" in row} == {
            (case_id, version)
            for case_id in ("EN-005", "EN-012", "TR-010")
            for version in ("v1", "v2")
        }
        assert all(row["duration_ms"] >= 0 for row in attempts)
    else:
        assert not list(tmp_path.iterdir())
    assert len(requests) == 48
    for index, case in enumerate(cases):
        first, second = requests[2 * index : 2 * index + 2]
        assert first["input"] == second["input"] == case.ticket_text
        assert first["instructions"] == runner.INSTRUCTIONS
        assert second["instructions"] == runner.PROMPTS["v2"] != runner.INSTRUCTIONS
        assert first | {"instructions": second["instructions"]} == second
    before, after = (report["scores"][version] for version in ("v1", "v2"))
    for run in (before, after):
        measurements = run["measurements"]
        assert measurements["input_tokens"] == 23 * 90
        assert measurements["output_tokens"] == 23 * 10
        assert measurements["cached_tokens"] == 0
        assert measurements["input_tokens_missing"] == 1
        assert measurements["returned_models"] == ["test-model"]
        assert run["outcomes"] == {"valid": 23, "invalid": 1}
        assert run["priority"]["coverage"] == 23 / 24
        assert run["priority"]["accuracy"] == 10 / 24
        assert (
            run["category"]["accuracy"]
            == sum(
                c.expected_category == "notifications" and c.id != "EN-011"
                for c in cases
            )
            / 24
        )
        assert (
            run["needs_human_review"]["accuracy"]
            == sum(not c.needs_human_review and c.id != "EN-011" for c in cases) / 24
        )
    assert before["priority"]["urgent_precision"] is None
    assert after["priority"]["urgent_precision"] == 1 / 2
    assert after["priority"]["urgent_recall"] == 1 / 6
    assert after["routine_predicted_urgent"] == ["TR-001"]
    assert report["changes"]["priority"] == {
        "improved": ["EN-001"],
        "regressed": ["TR-001"],
        "changed_still_wrong": [],
    }


def test_comparison_refuses_a_reserved_case_before_calling_providers(runner):
    cases = runner.load_v2_development_cases()
    cases[0] = cases[0].model_copy(update={"split": "held-out"})
    providers = {"v1": Mock(), "v2": Mock()}
    with pytest.raises(ValueError, match="development split"):
        runner.compare(providers, cases)
    for provider in providers.values():
        provider.request_suggestion.assert_not_called()


def test_measured_latency_and_unknown_usage(runner):
    rows = [
        dict(
            duration_ms=i,
            model=None,
            input_tokens=None,
            output_tokens=None,
            cached_tokens=None,
        )
        for i in range(1, 25)
    ]
    metrics = runner.measurements(rows)
    assert metrics["mean_ms"] == 12.5
    assert metrics["p95_ms"] == 23
    assert metrics["input_tokens"] is None
    assert metrics["input_tokens_missing"] == 24


def test_paid_run_stops_on_rejected_credentials(runner, tmp_path):
    response = httpx2.Response(
        401, request=httpx2.Request("POST", "https://unit-test.invalid")
    )
    providers = {"v1": Mock(), "v2": Mock()}
    providers["v1"].request_suggestion.side_effect = runner.APIStatusError(
        "private details", response=response, body=None
    )
    with pytest.raises(runner.ComparisonStopped, match="HTTP 401"):
        runner.compare(
            providers, runner.load_v2_development_cases(), directory=tmp_path
        )
    providers["v1"].request_suggestion.assert_called_once()
    providers["v2"].request_suggestion.assert_not_called()
    saved = (tmp_path / "attempts.jsonl").read_text()
    assert "private details" not in saved
    assert json.loads(saved)["http_status"] == 401
