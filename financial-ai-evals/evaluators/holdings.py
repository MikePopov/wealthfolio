"""Check aggregate holdings against a symbol-to-quantity reference."""

from math import isfinite


def evaluate_holdings(expected: dict, actual: list) -> dict:
    """Check symbols, quantities, duplicates and absence of cash.

    Quantities must be finite JSON numbers and match exactly. Order is irrelevant.
    This evaluator expects aggregate positions (one row per symbol), and does
    not evaluate metadata or the assistant's final answer.
    """
    errors = []
    if not isinstance(actual, list):
        return {"passed": False, "errors": ["Holdings must be a list"]}

    seen = set()
    for index, row in enumerate(actual):
        if not isinstance(row, dict):
            errors.append(f"Holding {index} must be an object")
            continue
        symbol = row.get("symbol")
        if not isinstance(symbol, str) or not symbol:
            errors.append(f"Holding {index} has invalid symbol")
            continue
        if row.get("holdingType") == "Cash":
            errors.append(f"Cash position is excluded: {symbol}")
        if symbol in seen:
            errors.append(f"Duplicate symbol: {symbol}")
        seen.add(symbol)
        if symbol not in expected:
            errors.append(f"Unexpected symbol: {symbol}")
        quantity = row.get("quantity")
        if (
            isinstance(quantity, bool)
            or not isinstance(quantity, (int, float))
            or not isfinite(quantity)
        ):
            errors.append(f"Invalid quantity for {symbol}")
        elif symbol in expected and quantity != expected[symbol]:
            errors.append(f"Quantity mismatch for {symbol}: expected {expected[symbol]}, got {quantity}")

    for symbol in sorted(expected.keys() - seen):
        errors.append(f"Missing symbol: {symbol}")
    return {"passed": not errors, "errors": errors}


def evaluate_holdings_output(expected: dict, output: dict) -> dict:
    """Check a complete expected portfolio, including tool count metadata.

    Missing optional truncation fields mean no truncation, matching the tool DTO.
    This scenario expects all reference positions, not a deliberately limited page.
    """
    if not isinstance(output, dict):
        return {"passed": False, "errors": ["Holdings output must be an object"]}
    result = evaluate_holdings(expected, output.get("holdings"))
    errors = result["errors"]
    truncated = output.get("truncated", False)
    if not isinstance(truncated, bool) or truncated:
        errors.append("truncated must be false or absent for the complete portfolio")
    if "originalCount" in output:
        count = output["originalCount"]
        if isinstance(count, bool) or not isinstance(count, int) or count != len(expected):
            errors.append("originalCount must equal the expected non-cash position count")
    return {"passed": not errors, "errors": errors}
