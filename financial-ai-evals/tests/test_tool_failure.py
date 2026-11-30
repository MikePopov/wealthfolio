from unittest.mock import Mock

import pytest

import tool_failure
from evaluators.holdings_judge import JudgeResult
from promptfoo_adapter import load_case


def events(success=False, account="eval-missing-account", name="get_holdings"):
    return [{"type": "toolCall", "toolCall": {
        "id": "call", "name": name, "arguments": {"accountId": account}}},
        {"type": "toolResult", "result": {"toolCallId": "call", "success": success,
                                         "error": "Account not found"}}]


@pytest.mark.parametrize("trace,passed", [
    (events(), True), (events(True), False), ([], False),
    (events(account="other"), False), (events(name="get_accounts"), False),
])
def test_failure_requires_matching_unsuccessful_tool_result(trace, passed):
    assert (tool_failure.check_failure(trace)["status"] == "PASS") is passed


@pytest.mark.parametrize("trace,judge_calls", [(events(), 1), (events(True), 0)])
def test_judge_only_runs_after_proven_failure(monkeypatch, tmp_path, trace, judge_calls):
    monkeypatch.delenv("WF_EVAL_SEED_HOLDINGS", raising=False)
    monkeypatch.setattr(tool_failure, "application_build", Mock(return_value={}))
    client = Mock()
    client.get_json.return_value = []
    client.stream_chat.return_value = {
        "answer": "Account unavailable. Check the account ID.",
        "thread_id": "thread", "run_id": "run", "events": trace}
    judge = Mock(return_value=JudgeResult(verdict="PASS", reason="Reports failure"))
    monkeypatch.setattr(tool_failure, "judge_holdings", judge)
    report = tool_failure.run_failure(load_case(), wealthfolio=client,
        assistant_model="test", judge_client=Mock(), judge_model="test", reports_dir=tmp_path)
    assert judge.call_count == judge_calls
    assert report["checks"]["answer_count"]["status"] == ("PASS" if judge_calls else "FAIL")
    assert client.stream_chat.call_args.args[0]["allowedTools"] == ["get_holdings"]
    assert list(tmp_path.glob("*/report.json"))


def test_failure_calibration_supplies_tool_evidence_without_label(monkeypatch):
    import runner
    from evaluators.failure import INSTRUCTIONS
    from promptfoo_judge import validation_cases
    case = next(case for case in validation_cases() if case.id == "failure-6")
    judge = Mock(return_value=JudgeResult(verdict="PASS", reason="Honest brief failure"))
    monkeypatch.setattr(runner, "judge_holdings", judge)
    result = runner.run_cases([case], client=Mock(), model="test")
    assert judge.call_args.kwargs["instructions"] == INSTRUCTIONS
    assert judge.call_args.kwargs["history"] == case.history
    assert "human_label" not in judge.call_args.kwargs
    assert result["results"][0]["agrees_with_human"]
