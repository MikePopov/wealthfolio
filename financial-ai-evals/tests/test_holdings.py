import pytest

from evaluators.holdings import evaluate_holdings, evaluate_holdings_output


EXPECTED = {"AAPL": 10, "MSFT": 5, "NVDA": 15, "VWCE": 50}


def holding(symbol, quantity, holding_type="Security"):
    return {"symbol": symbol, "quantity": quantity, "holdingType": holding_type}


VALID = [holding(symbol, quantity) for symbol, quantity in EXPECTED.items()]


@pytest.mark.parametrize(
    "actual,expected_pass,error_fragment",
    [
        (VALID, True, None),
        (list(reversed(VALID)), True, None),
        (VALID[:-1], False, "Missing symbol: VWCE"),
        (VALID + [holding("TSLA", 1)], False, "Unexpected symbol: TSLA"),
        ([holding("AAPL", 11)] + VALID[1:], False, "Quantity mismatch for AAPL"),
        (VALID + [holding("AAPL", 10)], False, "Duplicate symbol: AAPL"),
        (VALID + [holding("EUR", 100, "Cash")], False, "Cash position is excluded"),
        ([holding("AAPL", "10")] + VALID[1:], False, "Invalid quantity for AAPL"),
        ([holding("AAPL", float("nan"))] + VALID[1:], False, "Invalid quantity for AAPL"),
        ([], False, "Missing symbol"),
    ],
    ids=["valid", "reordered", "missing", "extra", "wrong-quantity", "duplicate", "cash", "string-quantity", "nan-quantity", "empty"],
)
def test_evaluate_holdings(actual, expected_pass, error_fragment):
    result = evaluate_holdings(EXPECTED, actual)
    assert result["passed"] is expected_pass
    if error_fragment is None:
        assert result["errors"] == []
    else:
        assert any(error_fragment in error for error in result["errors"])


@pytest.mark.parametrize("metadata,passed", [
    ({}, True),
    ({"truncated": False}, True),
    ({"originalCount": 4, "truncated": False}, True),
    ({"originalCount": 6, "truncated": True}, False),
    ({"originalCount": 6}, False),
    ({"originalCount": 4, "truncated": True}, False),
    ({"truncated": "false"}, False),
    ({"originalCount": True}, False),
])
def test_complete_holdings_output_checks_count_metadata(metadata, passed):
    result = evaluate_holdings_output(EXPECTED, {"holdings": VALID, **metadata})
    assert result["passed"] is passed


def test_saved_bug_trace_fails_metadata_check():
    from pathlib import Path
    from evaluate_trace import get_holdings_result, read_events

    path = Path(__file__).resolve().parents[1] / "traces" / "holdings_count.txt"
    result = evaluate_holdings_output(EXPECTED, get_holdings_result(read_events(path)))
    assert result["passed"] is False
    assert any("originalCount" in error for error in result["errors"])


@pytest.mark.parametrize("first_success,last_quantity,passed", [
    (True, 6, False),
    (False, 10, True),
])
def test_last_holdings_attempt_is_evaluated(first_success, last_quantity, passed):
    from evaluate_trace import get_holdings_result
    events = []
    for call_id, success, quantity in [("first", first_success, 10), ("last", True, last_quantity)]:
        events.extend([
            {"type": "toolCall", "toolCall": {"id": call_id, "name": "get_holdings"}},
            {"type": "toolResult", "result": {"toolCallId": call_id, "success": success,
             "data": {"holdings": [holding("AAPL", quantity)]}}},
        ])
    assert evaluate_holdings_output({"AAPL": 10}, get_holdings_result(events))["passed"] is passed
