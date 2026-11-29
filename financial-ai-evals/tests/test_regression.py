"""Offline protocol and orchestration tests for live regression execution."""

import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evaluate_trace import read_events
from evaluators.holdings_judge import JudgeError, JudgeResult
from regression import RegressionCase, run_regression, validate_portfolio
from wealthfolio_client import WealthfolioClient, WealthfolioError, validate_completed_trace


ROOT = Path(__file__).resolve().parents[1]
CASE = RegressionCase.model_validate_json((ROOT / "datasets" / "holdings_regression.json").read_text())


def snapshot():
    return [
        {"holdingType": "security", "instrument": {"symbol": symbol}, "quantity": str(quantity)}
        for symbol, quantity in CASE.expected_holdings.items()
    ] + [{"holdingType": "cash", "localCurrency": currency} for currency in CASE.cash_currencies]


def events():
    identity = {"threadId": "test-thread", "runId": "test-run"}
    excerpt = read_events(ROOT / "traces" / "holdings_count.txt")
    return [
        {"type": "system", **identity},
        *[{**event, **identity} for event in excerpt],
        {"type": "done", **identity, "message": {"content": {"parts": [
            {"type": "text", "content": "You have 6 holdings, excluding cash."},
        ]}}},
    ]


def test_regression_calls_assistant_once_and_retains_both_failures(tmp_path):
    wealthfolio = Mock(origin="http://127.0.0.1:8088")
    wealthfolio.get_json.return_value = snapshot()
    wealthfolio.stream_chat.return_value = validate_completed_trace(events())
    client = Mock()
    client.responses.parse.return_value = SimpleNamespace(
        status="completed", output_parsed=JudgeResult(verdict="FAIL", reason="6 is not 4"),
    )
    report = run_regression(
        CASE, wealthfolio=wealthfolio, assistant_model="test-assistant",
        judge_client=client, judge_model="test-judge", reports_dir=tmp_path,
    )
    assert report["checks"]["tool_data"]["status"] == "FAIL"
    assert report["checks"]["answer_count"]["status"] == "FAIL"
    wealthfolio.stream_chat.assert_called_once()
    request = wealthfolio.stream_chat.call_args.args[0]
    assert request == {"content": CASE.question, "config": {"provider": "openai", "model": "test-assistant"}}
    assert "human_label" not in json.loads(client.responses.parse.call_args.kwargs["input"])
    assert len(list(tmp_path.glob("*/report.json"))) == 1


def test_bad_portfolio_prevents_assistant_and_judge_calls(tmp_path):
    wealthfolio = Mock(origin="http://127.0.0.1:8088")
    wealthfolio.get_json.return_value = snapshot()[:-1]
    judge = Mock()
    with pytest.raises(WealthfolioError, match="precondition"):
        run_regression(CASE, wealthfolio=wealthfolio, assistant_model="test",
                       judge_client=judge, judge_model="test", reports_dir=tmp_path)
    wealthfolio.stream_chat.assert_not_called()
    judge.responses.parse.assert_not_called()


def test_judge_failure_keeps_tool_result_and_is_not_answer_fail(tmp_path):
    wealthfolio = Mock(origin="http://127.0.0.1:8088")
    wealthfolio.get_json.return_value = snapshot()
    wealthfolio.stream_chat.return_value = validate_completed_trace(events())
    client = Mock()
    client.responses.parse.side_effect = JudgeError("sensitive-provider-message")
    report = run_regression(
        CASE, wealthfolio=wealthfolio, assistant_model="test",
        judge_client=client, judge_model="test", reports_dir=tmp_path,
    )
    assert report["checks"]["tool_data"]["status"] == "FAIL"
    assert report["checks"]["answer_count"] == {"status": "ERROR", "error_type": "JudgeError"}
    assert "sensitive-provider-message" not in json.dumps(report)


def test_stream_failure_writes_sanitized_report_without_judging(tmp_path):
    wealthfolio = Mock(origin="http://127.0.0.1:8088")
    wealthfolio.get_json.return_value = snapshot()
    wealthfolio.stream_chat.side_effect = WealthfolioError("Assistant stream returned an error event")
    client = Mock()
    with pytest.raises(WealthfolioError):
        run_regression(CASE, wealthfolio=wealthfolio, assistant_model="test",
                       judge_client=client, judge_model="test", reports_dir=tmp_path)
    client.responses.parse.assert_not_called()
    report = json.loads(next(tmp_path.glob("*/report.json")).read_text())
    assert report["execution_error"] == "AssistantExecutionError"
    assert not report["checks"]


def test_disabled_provider_prevents_chat_calls(tmp_path):
    wealthfolio = Mock(origin="http://127.0.0.1:8088")
    wealthfolio.require_provider.side_effect = WealthfolioError("Provider disabled")
    with pytest.raises(WealthfolioError):
        run_regression(CASE, wealthfolio=wealthfolio, assistant_model="test",
                       judge_client=Mock(), judge_model="test", reports_dir=tmp_path)
    wealthfolio.get_json.assert_not_called()
    wealthfolio.stream_chat.assert_not_called()


def test_preflight_accepts_decimal_strings():
    validate_portfolio(snapshot(), CASE)


@pytest.mark.parametrize("change", ["missing-done", "mixed-run", "truncated", "empty-answer"])
def test_incomplete_or_inconsistent_trace_is_execution_error(change):
    data = events()
    if change == "missing-done":
        data.pop()
    elif change == "mixed-run":
        data[1]["runId"] = "another-run"
    elif change == "truncated":
        data[-1]["message"]["content"]["truncated"] = True
    else:
        data[-1]["message"]["content"]["parts"] = []
    with pytest.raises(WealthfolioError):
        validate_completed_trace(data)


def test_stream_saves_raw_events_and_uses_final_message(monkeypatch, tmp_path):
    opener = Mock()
    data = events()
    opener.open.return_value = io.BytesIO("\n".join(json.dumps(row) for row in data).encode())
    monkeypatch.setattr("wealthfolio_client.build_opener", Mock(return_value=opener))
    path = tmp_path / "trace.ndjson"
    run = WealthfolioClient("http://localhost:8088").stream_chat({"content": "question"}, path)
    assert read_events(path) == data
    assert run["answer"] == "You have 6 holdings, excluding cash."
    assert opener.open.call_args.args[0].get_method() == "POST"


def test_stream_keeps_partial_trace_on_error(monkeypatch, tmp_path):
    opener = Mock()
    data = [events()[0], {"type": "error", "message": "sensitive-provider-message"}]
    opener.open.return_value = io.BytesIO("\n".join(json.dumps(row) for row in data).encode())
    monkeypatch.setattr("wealthfolio_client.build_opener", Mock(return_value=opener))
    path = tmp_path / "trace.ndjson"
    client = WealthfolioClient("http://localhost:8088")
    with pytest.raises(WealthfolioError) as error:
        client.stream_chat({"content": "question"}, path)
    assert "sensitive-provider-message" not in str(error.value)
    assert read_events(path) == data
    assert client.created_thread_ids == ["test-thread"]


def test_api_delete_accepts_empty_no_content_response(monkeypatch):
    opener = Mock()
    opener.open.return_value = io.BytesIO(b"")
    monkeypatch.setattr("wealthfolio_client.build_opener", Mock(return_value=opener))
    client = WealthfolioClient("http://localhost:18088")
    assert client.request_json("/api/v1/accounts/test", method="DELETE") is None
    assert opener.open.call_args.args[0].get_method() == "DELETE"
