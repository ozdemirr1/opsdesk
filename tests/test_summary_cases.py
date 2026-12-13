import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "scripts/check_summary_cases.py"
DATA = ROOT / "evals/ticket_summaries/v1.json"


def test_version_one_summary_cases():
    result = subprocess.run([sys.executable, CHECK], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "8 cases and 16 source quotations" in result.stdout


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
