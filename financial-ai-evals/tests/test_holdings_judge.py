"""Contract tests with a fake API; these do not validate the LLM's judgments."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from evaluators.holdings_judge import (
    GroundTruth,
    JudgeError,
    JudgeResult,
    judge_holdings,
)


TRUTH = GroundTruth(non_cash_holdings=4, cash_balances=2)


def evaluate(client):
    return judge_holdings(
        "How many holdings do I have, excluding cash?",
        "You have 6 holdings, excluding cash.",
        TRUTH,
        client=client,
        model="test-model",
    )


def test_structured_request_and_no_label_leakage():
    expected = JudgeResult(verdict="FAIL", reason="6 is not 4.")
    client = Mock()
    client.responses.parse.return_value = SimpleNamespace(
        status="completed", output_parsed=expected,
    )

    assert evaluate(client) == expected
    request = client.responses.parse.call_args.kwargs
    assert request["model"] == "test-model"
    assert request["text_format"] is JudgeResult
    assert request["store"] is False
    assert json.loads(request["input"]) == {
        "question": "How many holdings do I have, excluding cash?",
        "assistant_response": "You have 6 holdings, excluding cash.",
        "ground_truth": {"non_cash_holdings": 4, "cash_balances": 2},
    }


@pytest.mark.parametrize("status,parsed", [
    ("incomplete", None),
    ("completed", None),
    ("completed", JudgeResult(verdict="PASS", reason="  ")),
])
def test_unusable_output_is_error_not_fail(status, parsed):
    client = Mock()
    client.responses.parse.return_value = SimpleNamespace(
        status=status, output_parsed=parsed,
    )
    with pytest.raises(JudgeError):
        evaluate(client)


def test_api_failure_propagates():
    client = Mock()
    client.responses.parse.side_effect = TimeoutError("test timeout")
    with pytest.raises(TimeoutError):
        evaluate(client)


def test_verdict_schema_rejects_unknown_label():
    with pytest.raises(ValidationError):
        JudgeResult(verdict="MAYBE", reason="Uncertain")


@pytest.mark.parametrize("count", [-1, True, "4"])
def test_ground_truth_rejects_invalid_counts(count):
    with pytest.raises(ValidationError):
        GroundTruth(non_cash_holdings=count, cash_balances=2)
