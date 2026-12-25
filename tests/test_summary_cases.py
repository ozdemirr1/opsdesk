import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import get_args

import pytest

from opsdesk.tickets.suggestion import TicketCategory

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "scripts/check_summary_cases.py"
DATA = ROOT / "evals/ticket_summaries/v1.json"
V2_CASES = DATA.with_name("v2.json")


def test_version_one_summary_cases():
    result = subprocess.run([sys.executable, CHECK], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "8 cases and 16 source quotations" in result.stdout


def test_expanded_cases_preserve_development_examples_and_validate_labels():
    path = DATA.with_name("v2.json")
    result = subprocess.run(
        [sys.executable, CHECK, path], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    cases = json.loads(path.read_text())
    by_id = {case["id"]: case for case in cases}
    for original in json.loads(DATA.read_text()):
        assert by_id[original["id"]] == original
    for case in cases:
        assert case["expected_category"] in get_args(TicketCategory), case["id"]


@pytest.mark.parametrize("defect", ["duplicate", "missing_evidence"])
def test_summary_case_checker_rejects_invalid_data(tmp_path, defect):
    cases = json.loads(DATA.read_text())
    if defect == "duplicate":
        cases[1]["id"] = cases[0]["id"]
        expected = "Duplicate case ID"
    else:
        cases[0]["expected_facts"][0]["evidence"] = "An invented quotation."
        expected = "evidence is missing from the ticket"
    altered = tmp_path / "cases.json"
    altered.write_text(json.dumps(cases))
    result = subprocess.run(
        [sys.executable, CHECK, altered], capture_output=True, text=True
    )
    assert result.returncode == 1
    assert expected in result.stderr


def development_ids(path):
    return subprocess.run(
        [sys.executable, CHECK, "--v2-development-ids", path],
        capture_output=True,
        text=True,
    )


def test_v2_development_selection_excludes_the_reserved_cases():
    cases = json.loads(V2_CASES.read_text())
    reserved = {c["id"]: c["scenario"] for c in cases if c["split"] == "held-out"}
    assert reserved == {
        "TR-013": "routine",
        "EN-013": "critical",
        "EN-014": "ambiguous",
        "TR-014": "long",
        "EN-015": "misleading",
        "TR-015": "language",
    }
    result = development_ids(V2_CASES)
    assert result.returncode == 0, result.stderr
    selected = result.stdout.splitlines()
    assert len(selected) == 24
    assert Counter(c["language"] for c in cases if c["id"] in selected) == {
        "tr": 12,
        "en": 12,
    }
    assert Counter(c["scenario"] for c in cases) == {
        "routine": 10,
        "critical": 5,
        "ambiguous": 5,
        "long": 3,
        "misleading": 5,
        "language": 2,
    }
    assert selected == [c["id"] for c in cases if c["id"] not in reserved]


@pytest.mark.parametrize("case_id", ["TR-013", "TR-001"])
def test_v2_rejects_changed_split_before_comparison(tmp_path, case_id):
    cases = json.loads(V2_CASES.read_text())
    case = next(c for c in cases if c["id"] == case_id)
    case["split"] = "development" if case["split"] == "held-out" else "held-out"
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(cases))
    result = development_ids(path)
    assert result.returncode == 1
    assert "Unexpected v2 held-out IDs" in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("defect", ["missing", "extra", "renamed"])
def test_v2_rejects_development_id_drift(tmp_path, defect):
    cases = json.loads(V2_CASES.read_text())
    example = next(c for c in cases if c["id"] == "EN-012")
    if defect == "missing":
        cases.remove(example)
    elif defect == "extra":
        cases.append(dict(example, id="EN-999"))
    else:
        example["id"] = "EN-999"
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(cases))
    result = development_ids(path)
    assert result.returncode == 1
    assert "Unexpected v2 development IDs" in result.stderr
    assert not result.stdout
