"""Evaluate a Wealthfolio trace containing concatenated JSON events."""

import json
from pathlib import Path

from evaluators.holdings import evaluate_holdings_output


EXPECTED = {"AAPL": 10, "MSFT": 5, "NVDA": 15, "VWCE": 50}


def read_events(path: str | Path) -> list[dict]:
    content = Path(path).read_text(encoding="utf-8")
    decoder = json.JSONDecoder()
    events = []
    position = 0
    while position < len(content):
        while position < len(content) and content[position].isspace():
            position += 1
        if position >= len(content):
            break
        event, position = decoder.raw_decode(content, position)
        if not isinstance(event, dict):
            raise ValueError("Trace events must be JSON objects")
        events.append(event)
    return events


def get_holdings_result(events: list[dict]) -> dict:
    call_ids = {
        event["toolCall"]["id"]
        for event in events
        if event.get("type") == "toolCall"
        and event.get("toolCall", {}).get("name") == "get_holdings"
    }
    for event in reversed(events):
        if event.get("type") != "toolResult":
            continue
        result = event.get("result", {})
        if result.get("toolCallId") not in call_ids:
            continue
        if result.get("success") is not True:
            raise ValueError("get_holdings tool call failed")
        data = result.get("data", {})
        if isinstance(data, dict) and "holdings" in data:
            return data
    raise ValueError("No holdings tool result found")


if __name__ == "__main__":
    events = read_events(Path(__file__).parent / "traces" / "holdings_count.txt")
    tool_data = get_holdings_result(events)
    result = evaluate_holdings_output(EXPECTED, tool_data)
    print("Tool Evaluation:", result)
    print("Original count:", tool_data.get("originalCount"))
    print("Truncated:", tool_data.get("truncated"))
    raise SystemExit(0 if result["passed"] else 1)
