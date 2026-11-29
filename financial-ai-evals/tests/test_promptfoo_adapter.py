"""Keep the viewer bridge from changing execution or exposing credentials."""

from unittest.mock import Mock

import pytest

import promptfoo_adapter as adapter


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.setenv("WF_EVAL_ASSISTANT_MODEL", "test-assistant")
    monkeypatch.setenv("WF_EVAL_JUDGE_MODEL", "test-judge")
    monkeypatch.setenv("WF_EVAL_URL", "http://127.0.0.1:8088")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WF_EVAL_SEED_HOLDINGS", raising=False)
    wealthfolio = Mock()
    wealthfolio.read_openai_key.return_value = "fake-private-key"
    monkeypatch.setattr(adapter, "WealthfolioClient", Mock(return_value=wealthfolio))
    judge = Mock()
    judge.return_value.__enter__ = Mock(return_value=Mock())
    judge.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(adapter, "OpenAI", judge)
    run = Mock(return_value={
        "answer": "4 holdings excluding cash",
        "checks": {"tool_data": {"status": "PASS", "errors": []},
                   "answer_count": {"status": "PASS", "reason": "Correct count"}},
    })
    monkeypatch.setattr(adapter, "run_regression", run)
    return wealthfolio, run


def test_both_assertions_reuse_one_run_without_returning_key(bridge):
    wealthfolio, run = bridge
    response = adapter.call_api(adapter.load_case().question, {}, {})
    context = {"providerResponse": response}
    assert adapter.check_tool_data(response["output"], context)["pass"] is True
    assert adapter.check_answer(response["output"], context)["pass"] is True
    run.assert_called_once()
    wealthfolio.read_openai_key.assert_called_once()
    assert "fake-private-key" not in str(response)


def test_quality_failure_stays_a_failed_assertion(bridge):
    _, run = bridge
    run.return_value["checks"]["answer_count"] = {"status": "FAIL", "reason": "Wrong count"}
    response = adapter.call_api(adapter.load_case().question, {}, {})
    assert "error" not in response
    result = adapter.check_answer(response["output"], {"providerResponse": response})
    assert result == {"pass": False, "score": 0, "reason": "Wrong count"}


def test_judge_execution_failure_preserves_independent_tool_check(bridge):
    _, run = bridge
    run.return_value["checks"]["answer_count"] = {"status": "ERROR", "error_type": "JudgeError"}
    response = adapter.call_api(adapter.load_case().question, {}, {})
    assert "error" not in response
    context = {"providerResponse": response}
    assert adapter.check_tool_data(response["output"], context)["pass"]
    with pytest.raises(RuntimeError, match="JudgeError"):
        adapter.check_answer(response["output"], context)
    assert response["metadata"]["checks"]["tool_data"]["status"] == "PASS"


def test_api_error_contents_are_not_returned_to_viewer(bridge):
    wealthfolio, run = bridge
    wealthfolio.read_openai_key.side_effect = OSError("private-credential-content")
    response = adapter.call_api(adapter.load_case().question, {}, {})
    assert response == {"error": "Eval execution error: OSError"}
    run.assert_not_called()


def test_changed_prompt_does_not_read_key_or_call_assistant(bridge):
    wealthfolio, run = bridge
    response = adapter.call_api("Unexpected prompt", {}, {})
    assert "error" in response
    wealthfolio.read_openai_key.assert_not_called()
    run.assert_not_called()


def test_seeded_mode_uses_the_shared_fixture_runner(bridge, monkeypatch):
    import scenario_fixture
    _, run = bridge
    seeded = Mock(return_value=run.return_value)
    monkeypatch.setenv("WF_EVAL_SEED_HOLDINGS", "1")
    monkeypatch.setattr(scenario_fixture, "run_seeded_regression", seeded)
    response = adapter.call_api(adapter.load_case().question, {}, {})
    assert response["output"] == "4 holdings excluding cash"
    seeded.assert_called_once()
    run.assert_not_called()
