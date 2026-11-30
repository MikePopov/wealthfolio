from unittest.mock import Mock

import pytest

from dialogue import run_dialogue
from evaluators.holdings_judge import JudgeResult
from promptfoo_adapter import load_case
from wealthfolio_client import WealthfolioError


@pytest.mark.parametrize("failure", [None, "quality", "execution"])
def test_dialogue_reuses_thread_and_exposes_failed_step(monkeypatch, tmp_path, failure):
    import dialogue
    monkeypatch.delenv("WF_EVAL_SEED_HOLDINGS", raising=False)
    monkeypatch.setattr(dialogue, "application_build", Mock(return_value={}))
    monkeypatch.setattr(dialogue, "validate_portfolio", Mock())
    client = Mock()
    answers = [
        {"thread_id": "thread", "run_id": str(i), "answer": str(i), "events": []}
        for i in range(3)
    ]
    if failure == "execution":
        answers[1] = WealthfolioError("Failed")
    client.stream_chat.side_effect = answers
    judge = Mock(side_effect=[
        JudgeResult(verdict="PASS", reason="Correct"),
        JudgeResult(verdict="FAIL" if failure == "quality" else "PASS", reason="Count"),
        JudgeResult(verdict="PASS", reason="Correct"),
    ])
    monkeypatch.setattr(dialogue, "judge_holdings", judge)
    monkeypatch.setattr(dialogue, "get_holdings_result", Mock(return_value={}))
    monkeypatch.setattr(dialogue, "evaluate_holdings_output", Mock(return_value={"passed": True}))
    monkeypatch.setattr(dialogue, "evaluate_cash", Mock(return_value={"passed": True}))
    report = run_dialogue(load_case(), wealthfolio=client, assistant_model="test",
                          judge_client=Mock(), judge_model="test", reports_dir=tmp_path)
    requests = [call.args[0] for call in client.stream_chat.call_args_list]
    assert "threadId" not in requests[0]
    assert requests[1]["threadId"] == "thread"
    assert report["steps"][1]["status"] == {"quality": "FAIL", "execution": "ERROR"}.get(failure, "PASS")
    assert report["steps"][2]["status"] == ("SKIPPED" if failure == "execution" else "PASS")
    if failure != "execution":
        assert len(judge.call_args.kwargs["history"]) == 4
    assert list(tmp_path.glob("*/report.json"))


def test_total_calibration_passes_history_without_human_label(monkeypatch):
    import runner
    from evaluators.total import TOTAL_INSTRUCTIONS
    from promptfoo_judge import validation_cases

    case = next(case for case in validation_cases() if case.id == "total-3")
    judge = Mock(return_value=JudgeResult(verdict="PASS", reason="Correct contextual total"))
    monkeypatch.setattr(runner, "judge_holdings", judge)
    report = runner.run_cases([case], client=Mock(), model="test")
    assert judge.call_args.kwargs["history"] == case.history
    assert len(case.history) == 4
    assert judge.call_args.kwargs["instructions"] == TOTAL_INSTRUCTIONS
    assert "human_label" not in judge.call_args.kwargs
    assert report["results"][0]["agrees_with_human"]
