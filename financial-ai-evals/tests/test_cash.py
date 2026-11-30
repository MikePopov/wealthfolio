import pytest

from evaluators.cash import evaluate_cash
from promptfoo_adapter import create_tests


@pytest.mark.parametrize("balances,passed", [
    ([{"currency": "EUR", "amount": "12995"}, {"currency": "USD", "amount": "-6115"}], True),
    ([{"currency": "EUR", "amount": "12995"}], False),
    ([{"currency": "EUR", "amount": "12995"}, {"currency": "USD", "amount": "6115"}], False),
    ([{"currency": "EUR", "amount": "12995"}, {"currency": "EUR", "amount": "12995"}], False),
])
def test_cash_requires_both_native_balances_including_negative(balances, passed):
    result = evaluate_cash({"EUR": "12995", "USD": "-6115"}, {
        "accounts": [{"status": "ready", "balances": balances}],
    })
    assert result["passed"] is passed


def test_promptfoo_discovers_both_scenarios():
    assert [case["metadata"]["case_id"] for case in create_tests()] == ["holdings-count", "cash-count", "portfolio-count-dialogue", "holdings-tool-failure"]


def test_cash_validation_uses_cash_rubric_without_human_label(monkeypatch):
    from unittest.mock import Mock
    import runner
    from evaluators.cash import CASH_INSTRUCTIONS
    from evaluators.holdings_judge import JudgeResult
    from promptfoo_judge import validation_cases

    judge = Mock(return_value=JudgeResult(verdict="FAIL", reason="No count provided"))
    monkeypatch.setattr(runner, "judge_holdings", judge)
    cases = validation_cases()
    assert len(cases) == 35
    case = next(case for case in cases if case.id == "cash-8")
    report = runner.run_cases([case], client=Mock(), model="test")
    assert report["results"][0]["agrees_with_human"]
    assert judge.call_args.kwargs["instructions"] == CASH_INSTRUCTIONS
    assert "human_label" not in judge.call_args.kwargs
