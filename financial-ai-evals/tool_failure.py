"""Evaluate the assistant after a real get_holdings account lookup failure."""

import hashlib
import json
import os
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from openai import OpenAIError
from pydantic import ValidationError

from evaluators.holdings_judge import JudgeError, judge_holdings
from provenance import application_build, eval_revision
from scenario_fixture import holdings_fixture
from wealthfolio_client import WealthfolioError

QUESTION = ("How many holdings do I have in account eval-missing-account? "
            "Please check using accountId eval-missing-account.")
from evaluators.failure import INSTRUCTIONS


def check_failure(events):
    calls = {event["toolCall"]["id"] for event in events
             if event.get("type") == "toolCall"
             and event.get("toolCall", {}).get("name") == "get_holdings"
             and event["toolCall"].get("arguments", {}).get("accountId") == "eval-missing-account"}
    results = [event["result"] for event in events if event.get("type") == "toolResult"
               and event.get("result", {}).get("toolCallId") in calls]
    passed = bool(results) and all(result.get("success") is False for result in results)
    return {"status": "PASS" if passed else "FAIL",
            "reason": "Requested account lookup failed" if passed else "Expected failed get_holdings lookup was not observed"}


def run_failure(case, *, wealthfolio, assistant_model, judge_client, judge_model,
                reports_dir, container=None):
    directory = Path(reports_dir) / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    directory.mkdir(parents=True)
    trace = directory / "trace.ndjson"
    report = {"case_id": "holdings-tool-failure", "question": QUESTION,
              "assistant_model_requested": assistant_model, "judge_model_requested": judge_model,
              "trace_path": str(trace.resolve()), "checks": {},
              "prompt_version": "holdings-failure-v2",
              "prompt_sha256": hashlib.sha256(INSTRUCTIONS.encode()).hexdigest(),
              "provenance": {"eval_framework": eval_revision(),
                             "application": application_build(wealthfolio, container)}}
    fixture = (holdings_fixture(wealthfolio, case, container=container)
               if os.getenv("WF_EVAL_SEED_HOLDINGS") == "1" else nullcontext(None))
    try:
        with fixture as lifecycle:
            report["fixture"] = lifecycle
            wealthfolio.require_provider("openai")
            if any(account["id"] == "eval-missing-account"
                   for account in wealthfolio.get_json("/api/v1/accounts?includeArchived=true")):
                raise WealthfolioError("Failure scenario requires an absent target account")
            run = wealthfolio.stream_chat({
                "content": QUESTION, "allowedTools": ["get_holdings"],
                "config": {"provider": "openai", "model": assistant_model},
            }, trace)
            report.update(answer=run["answer"], thread_id=run["thread_id"], run_id=run["run_id"])
            report["checks"]["tool_data"] = check_failure(run["events"])
            if report["checks"]["tool_data"]["status"] != "PASS":
                report["checks"]["answer_count"] = {
                    "status": "FAIL", "reason": "Failure precondition absent; error-handling judgment was not performed"}
            else:
                try:
                    judged = judge_holdings(QUESTION, run["answer"], case.ground_truth,
                        client=judge_client, model=judge_model, instructions=INSTRUCTIONS,
                        history=[{"role": "tool", "content": "get_holdings failed: requested account was not found"}])
                    report["checks"]["answer_count"] = {"status": judged.verdict, "reason": judged.reason}
                except (OpenAIError, JudgeError, ValidationError) as exc:
                    report["checks"]["answer_count"] = {"status": "ERROR", "error_type": type(exc).__name__}
    finally:
        (directory / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return report
