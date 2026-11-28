import json
from unittest.mock import Mock

import pytest

from evaluators.holdings_judge import JudgeError, JudgeResult
from metrics import calculate_metrics
from runner import GoldenCase, load_cases, run_cases


def case(case_id, label):
    return GoldenCase(
        id=case_id, question="How many holdings, excluding cash?",
        assistant_response="An answer", human_label=label,
        ground_truth={"non_cash_holdings": 4, "cash_balances": 2},
    )


def test_confusion_matrix_uses_fail_as_positive():
    result = calculate_metrics([
        ("FAIL", "FAIL"), ("FAIL", "FAIL"), ("PASS", "FAIL"),
        ("FAIL", "PASS"), ("PASS", "PASS"),
    ])
    assert (result["tp"], result["fp"], result["fn"], result["tn"]) == (2, 1, 1, 1)
    assert result["precision"] == pytest.approx(2 / 3)
    assert result["recall"] == pytest.approx(2 / 3)
    assert result["accuracy"] == pytest.approx(3 / 5)


def test_undefined_metrics_are_none():
    assert calculate_metrics([])["accuracy"] is None
    result = calculate_metrics([("PASS", "PASS")])
    assert result["precision"] is None
    assert result["recall"] is None


def test_runner_keeps_errors_out_of_metrics_and_continues(monkeypatch):
    judge = Mock(side_effect=[
        JudgeError("No verdict"), JudgeResult(verdict="FAIL", reason="Wrong count"),
        JudgeResult(verdict="PASS", reason="Correct count"),
    ])
    monkeypatch.setattr("runner.judge_holdings", judge)
    cases = [case("one", "FAIL"), case("two", "FAIL"), case("three", "FAIL")]
    report = run_cases(cases, client=Mock(), model="fake-model")
    assert report["total"] == 3
    assert report["errors"] == 1
    assert report["metrics"]["evaluated"] == 2
    assert report["metrics"]["tp"] == 1
    assert report["metrics"]["fn"] == 1
    assert report["results"][0]["status"] == "ERROR"
    assert "verdict" not in report["results"][0]
    assert report["results"][2]["agrees_with_human"] is False
    assert "human_label" not in judge.call_args.kwargs
    json.dumps(report)  # Report contains only JSON-compatible data.


@pytest.mark.parametrize("rows", [[], {}, [case("one", "PASS").model_dump()] * 2])
def test_dataset_rejects_empty_wrong_shape_or_duplicate_ids(tmp_path, rows):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(rows))
    with pytest.raises(ValueError):
        load_cases(path)
