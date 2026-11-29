"""Portfolio holdings: one assistant run, two explicit quality checks."""

from pathlib import Path

import pytest

from regression import RegressionCase, run_regression
from wealthfolio_client import WealthfolioClient, WealthfolioError


ROOT = Path(__file__).resolve().parents[1]


class TestPortfolioHoldings:
    def test_should_return_positions_matching_reference(self, holdings_run):
        result = holdings_run["checks"]["tool_data"]
        assert result["status"] == "PASS", result

    def test_should_report_correct_holdings_count(self, answer_result):
        assert answer_result["status"] == "PASS", answer_result


@pytest.fixture(scope="module")
def holdings_run(pytestconfig, judge_client, judge_model):
    base_url = pytestconfig.getoption("--wealthfolio-url")
    model = pytestconfig.getoption("--assistant-model")
    if not base_url or not model:
        pytest.fail("Pass --wealthfolio-url and --assistant-model", pytrace=False)
    case = RegressionCase.model_validate_json((ROOT / "datasets" / "holdings_regression.json").read_text())
    try:
        execute = run_regression
        if pytestconfig.getoption("--seed-holdings"):
            from scenario_fixture import run_seeded_regression
            execute = run_seeded_regression
        return execute(
            case, wealthfolio=WealthfolioClient(base_url), assistant_model=model,
            judge_client=judge_client, judge_model=judge_model,
            reports_dir=ROOT / "reports" / "regression",
            container=pytestconfig.getoption("--wealthfolio-container"),
        )
    except WealthfolioError as exc:
        pytest.fail(str(exc), pytrace=False)


@pytest.fixture
def answer_result(holdings_run):
    """Keep judge execution failures as setup ERRORs, distinct from quality FAILs."""
    result = holdings_run["checks"]["answer_count"]
    if result["status"] == "ERROR":
        pytest.fail(f"Judge execution error: {result['error_type']}", pytrace=False)
    return result
