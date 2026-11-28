import pytest

from evaluators.holdings import evaluate_holdings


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
