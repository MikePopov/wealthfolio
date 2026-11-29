"""Validate judge agreement without calling Wealthfolio chat or any model API."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import promptfoo_judge as adapter
from evaluators.holdings_judge import JudgeResult


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("WF_EVAL_JUDGE_MODEL", "test-judge")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-private-key")
    read_key = Mock(side_effect=AssertionError("Must use the supplied key"))
    monkeypatch.setattr(adapter, "read_local_key", read_key)
    client = Mock()
    factory = Mock()
    factory.return_value.__enter__ = Mock(return_value=client)
    factory.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(adapter, "OpenAI", factory)
    return client


@pytest.mark.parametrize("case_id,verdict,agrees", [
    ("case-1", "PASS", True), ("case-3", "FAIL", True), ("case-3", "PASS", False),
])
def test_agreement_includes_correct_rejection_and_hides_human_label(client, case_id, verdict, agrees):
    case = next(case for case in adapter.load_cases(adapter.DATASET) if case.id == case_id)
    client.responses.parse.return_value = SimpleNamespace(
        status="completed", output_parsed=JudgeResult(verdict=verdict, reason="Count assessment"),
    )
    prompt = f"{case.question}\n\nSaved assistant answer: {case.assistant_response}"
    response = adapter.call_api(prompt, {}, {"vars": {"case_id": case_id}})
    grade = adapter.check_agreement(response["output"], {"providerResponse": response})
    assert grade["pass"] is agrees
    assert response["output"] == verdict
    assert "fake-private-key" not in str(response)
    client.responses.parse.assert_called_once()
    model_input = json.loads(client.responses.parse.call_args.kwargs["input"])
    assert set(model_input) == {"question", "assistant_response", "ground_truth"}
    assert model_input["assistant_response"] == case.assistant_response


def test_judge_error_does_not_become_a_disagreement(client):
    case = adapter.load_cases(adapter.DATASET)[0]
    client.responses.parse.return_value = SimpleNamespace(status="failed")
    response = adapter.call_api(
        f"{case.question}\n\nSaved assistant answer: {case.assistant_response}",
        {}, {"vars": {"case_id": case.id}},
    )
    assert response["error"] == "Judge execution error: JudgeError"
    assert response["metadata"]["result"]["status"] == "ERROR"


def test_validation_report_keeps_provider_errors_in_totals(tmp_path):
    export_path = tmp_path / "promptfoo.json"
    report_path = tmp_path / "report.json"
    export_path.write_text(json.dumps({"results": {"results": [
        {"response": {"metadata": {"result": {
            "case_id": "case-3", "human_label": "FAIL", "status": "OK",
            "verdict": "FAIL", "agrees_with_human": True, "reason": "Incorrect count",
        }}}},
        {"response": {"error": "Provider unavailable"},
         "vars": {"case_id": "case-1", "human_label": "PASS"}},
    ]}}))
    adapter.save_validation_report(export_path, report_path, model="test-judge")
    report = json.loads(report_path.read_text())
    assert report["total"] == 2 and report["errors"] == 1
    assert report["metrics"]["evaluated"] == 1
    assert report["metrics"]["precision"] == 1 and report["metrics"]["recall"] == 1
    assert report["dataset_sha256"]
