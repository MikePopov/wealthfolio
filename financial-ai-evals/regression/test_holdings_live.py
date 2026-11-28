"""Live regression: one fresh assistant run, two independent quality checks."""

import pytest


@pytest.mark.parametrize("regression_check", ["tool_data", "answer_count"], indirect=True)
def test_holdings_count(regression_check):
    assert regression_check["status"] == "PASS", regression_check
