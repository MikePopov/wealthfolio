"""A module-scoped run gives both checks the same fresh assistant response."""

import json
from html import escape
from pathlib import Path

import pytest
import pytest_html

from regression import RegressionCase, run_regression
from wealthfolio_client import WealthfolioClient, WealthfolioError


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def holdings_run(pytestconfig, judge_client, judge_model):
    base_url = pytestconfig.getoption("--wealthfolio-url")
    model = pytestconfig.getoption("--assistant-model")
    if not base_url or not model:
        pytest.fail("Pass --wealthfolio-url and --assistant-model", pytrace=False)
    case = RegressionCase.model_validate_json((ROOT / "datasets" / "holdings_regression.json").read_text())
    try:
        return run_regression(
            case, wealthfolio=WealthfolioClient(base_url), assistant_model=model,
            judge_client=judge_client, judge_model=judge_model,
            reports_dir=ROOT / "reports" / "regression",
        )
    except WealthfolioError as exc:
        pytest.fail(str(exc), pytrace=False)


@pytest.fixture
def regression_check(request, holdings_run, extras):
    name = request.param
    check = holdings_run["checks"][name]
    details = {"check": name, "result": check, "answer": holdings_run["answer"],
               "question": holdings_run["request"]["content"],
               "trace_path": holdings_run["trace_path"],
               "thread_id": holdings_run["thread_id"], "tool_metadata": holdings_run.get("tool_metadata")}
    extras.append(pytest_html.extras.html(f"<pre>{escape(json.dumps(details, indent=2))}</pre>"))
    if check["status"] == "ERROR":
        pytest.fail(f"Judge execution error: {check['error_type']}", pytrace=False)
    return check
