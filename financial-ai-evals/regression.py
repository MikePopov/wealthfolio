"""Run one live holdings scenario without changing the assistant or portfolio."""

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4

from openai import OpenAIError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evaluate_trace import get_holdings_result
from evaluators.holdings import evaluate_holdings_output
from evaluators.holdings_judge import (
    GroundTruth, JUDGE_INSTRUCTIONS, PROMPT_VERSION, JudgeError, judge_holdings,
)
from wealthfolio_client import WealthfolioError
from provenance import application_build, eval_revision


class RegressionCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    expected_holdings: dict[str, int]
    ground_truth: GroundTruth
    cash_currencies: list[str]
    expected_cash: dict[str, str] | None = None


def validate_portfolio(snapshot, case):
    """Reject changed test data before sending anything to an LLM."""
    if not isinstance(snapshot, list):
        raise WealthfolioError("Portfolio precondition: invalid holdings response")
    try:
        # The REST domain DTO uses camelCase enums; the agent tool DTO uses "Cash".
        cash = [row for row in snapshot if row["holdingType"] == "cash"]
        securities = [row for row in snapshot if row["holdingType"] != "cash"]
        quantities = {}
        for row in securities:
            symbol = row["instrument"]["symbol"]
            if symbol in quantities:
                raise WealthfolioError("Portfolio precondition: duplicate positions")
            quantities[symbol] = Decimal(str(row["quantity"]))
        valid = (
            quantities == {symbol: Decimal(quantity) for symbol, quantity in case.expected_holdings.items()}
            and len(securities) == case.ground_truth.non_cash_holdings
            and len(cash) == case.ground_truth.cash_balances
            and sorted(row["localCurrency"] for row in cash) == sorted(case.cash_currencies)
        )
    except (KeyError, TypeError, InvalidOperation):
        raise WealthfolioError("Portfolio precondition: invalid position data") from None
    if not valid:
        raise WealthfolioError("Portfolio precondition: local data differs from the synthetic scenario")


def run_regression(case, *, wealthfolio, assistant_model, judge_client, judge_model, reports_dir,
                   container=None):
    # Require the existing enabled provider; do not toggle settings or seed data.
    wealthfolio.require_provider("openai")
    snapshot = wealthfolio.get_json("/api/v1/holdings/query", body={"filter": {"type": "all"}})
    validate_portfolio(snapshot, case)
    provenance = {"eval_framework": eval_revision(),
                  "application": application_build(wealthfolio, container)}
    directory = Path(reports_dir) / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    directory.mkdir(parents=True)
    trace_path = directory / "trace.ndjson"
    request = {"content": case.question, "config": {"provider": "openai", "model": assistant_model}}
    from evaluators.cash import CASH_INSTRUCTIONS, evaluate_cash
    instructions = CASH_INSTRUCTIONS if case.expected_cash is not None else JUDGE_INSTRUCTIONS
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "case_id": case.id,
        "case_sha256": hashlib.sha256(json.dumps(case.model_dump(), sort_keys=True).encode()).hexdigest(),
        "request": request,
        "assistant_model_requested": assistant_model,
        "judge_model_requested": judge_model,
        "prompt_version": "cash-count-v1" if case.expected_cash is not None else PROMPT_VERSION,
        "prompt_sha256": hashlib.sha256(instructions.encode()).hexdigest(),
        "trace_path": str(trace_path.resolve()),
        "checks": {},
        "provenance": provenance,
    }
    path = directory / "report.json"
    try:
        run = wealthfolio.stream_chat(request, trace_path)
        report.update(thread_id=run["thread_id"], run_id=run["run_id"], answer=run["answer"])
        try:
            data = get_holdings_result(run["events"], "get_cash_balances" if case.expected_cash is not None else "get_holdings")
        except (ValueError, KeyError, TypeError):
            report["checks"]["tool_data"] = {"status": "FAIL", "reason": "No usable get_holdings result"}
        else:
            result = (evaluate_cash(case.expected_cash, data) if case.expected_cash is not None
                      else evaluate_holdings_output(case.expected_holdings, data))
            report["checks"]["tool_data"] = {"status": "PASS" if result["passed"] else "FAIL", **result}
            report["tool_metadata"] = {key: data.get(key) for key in ("originalCount", "truncated")}
        try:
            judged = judge_holdings(
                case.question, run["answer"], case.ground_truth,
                client=judge_client, model=judge_model, instructions=instructions,
            )
        except (OpenAIError, JudgeError, ValidationError) as exc:
            report["checks"]["answer_count"] = {"status": "ERROR", "error_type": type(exc).__name__}
        else:
            report["checks"]["answer_count"] = {"status": judged.verdict, "reason": judged.reason}
    except WealthfolioError:
        report["execution_error"] = "AssistantExecutionError"
        raise
    finally:
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report
