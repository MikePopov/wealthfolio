"""Reports and fixtures for judge validation on saved answers."""

import hashlib
import json
from html import escape
from pathlib import Path

import pytest
import pytest_html

from runner import build_report, run_cases


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def judge_run(judge_model):
    cases, results = [], []
    yield cases, results
    if not results:
        return
    report = build_report(results, model=judge_model)
    report["dataset_sha256"] = hashlib.sha256(
        json.dumps([case.model_dump() for case in cases], sort_keys=True).encode()
    ).hexdigest()
    path = ROOT / "reports" / "judge_validation.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


@pytest.fixture
def judged_case(request, judge_client, judge_model, judge_run, extras):
    case = request.param
    report = run_cases([case], client=judge_client, model=judge_model)
    row = report["results"][0]
    judge_run[0].append(case)
    judge_run[1].append(row)
    details = json.dumps({"synthetic_case": case.model_dump(), "result": row}, indent=2)
    extras.append(pytest_html.extras.html(f"<pre>{escape(details)}</pre>"))
    extras.append(pytest_html.extras.json(report, name="Judge result"))
    if row["status"] == "ERROR":
        # A setup error is reported as ERROR by pytest, not a failed alignment assertion.
        pytest.fail(f"Judge execution error: {row['error_type']}", pytrace=False)
    return row
