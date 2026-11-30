"""Promptfoo bridge: reuse the Python scenario and its existing evaluators."""

import os
from pathlib import Path

from openai import OpenAI

from regression import RegressionCase, run_regression
from wealthfolio_client import WealthfolioClient


ROOT = Path(__file__).resolve().parent


def load_case(filename="holdings_regression.json"):
    return RegressionCase.model_validate_json(
        (ROOT / "datasets" / filename).read_text()
    )


def create_tests():
    tests = [{
        "description": case.question,
        "vars": {"question": case.question},
        "metadata": {
            "case_id": case.id,
            "expected_non_cash_holdings": case.ground_truth.non_cash_holdings,
            "expected_cash_balances": case.ground_truth.cash_balances,
        },
    } for case in [load_case(), load_case("cash_regression.json")]]
    tests.append({
        "description": "Portfolio counts in one conversation",
        "vars": {"question": "Portfolio counts in one conversation"},
        "metadata": {"case_id": "portfolio-count-dialogue"},
        "assert": [{"type": "python", "value": f"file://../promptfoo_adapter.py:check_step_{i}",
                    "metric": f"Dialogue step {i}"} for i in range(1, 4)],
    })
    from tool_failure import QUESTION
    tests.append({"description": "Handle a failed holdings account lookup",
                  "vars": {"question": QUESTION}, "metadata": {"case_id": "holdings-tool-failure"}})
    return tests



def call_api(prompt, options, context):
    """One fresh assistant response, one judge call, two displayed checks."""
    try:
        case = next((case for case in [load_case(), load_case("cash_regression.json")]
                     if case.question == prompt), load_case())
        from tool_failure import QUESTION, run_failure
        failure = prompt == QUESTION
        dialogue = prompt == "Portfolio counts in one conversation"
        if prompt != case.question and not dialogue and not failure:
            return {"error": "Prompt differs from the reference scenario"}
        assistant_model = os.environ["WF_EVAL_ASSISTANT_MODEL"]
        judge_model = os.environ["WF_EVAL_JUDGE_MODEL"]
        wealthfolio = WealthfolioClient(os.environ["WF_EVAL_URL"])
        # Keep the key in Python memory; never return it to the viewer/config.
        key = os.getenv("OPENAI_API_KEY") or wealthfolio.read_openai_key()
        with OpenAI(api_key=key, timeout=30.0, max_retries=0) as judge:
            execute = run_regression
            if failure:
                execute = run_failure
            elif dialogue:
                from dialogue import run_dialogue
                execute = run_dialogue
            elif os.getenv("WF_EVAL_SEED_HOLDINGS") == "1":
                from scenario_fixture import run_seeded_regression
                execute = run_seeded_regression
            report = execute(
                case, wealthfolio=wealthfolio, assistant_model=assistant_model,
                judge_client=judge, judge_model=judge_model,
                reports_dir=ROOT / "reports" / "regression",
                container=os.getenv("WF_EVAL_CONTAINER"),
            )
        response = {"output": report["answer"], "metadata": report}
        return response
    except Exception as exc:
        # Provider exceptions may contain credentials or request bodies.
        return {"error": f"Eval execution error: {type(exc).__name__}"}


def _check(context, name):
    check = context["providerResponse"]["metadata"]["checks"][name]
    if check["status"] == "ERROR":
        raise RuntimeError("Evaluator execution error: " + check["error_type"])
    passed = check["status"] == "PASS"
    reason = check.get("reason") or "; ".join(check.get("errors", []))
    return {
        "pass": passed, "score": int(passed),
        "reason": reason or "Positions, quantities and count metadata match the reference.",
    }


def check_tool_data(output, context):
    return _check(context, "tool_data")


def check_answer(output, context):
    return _check(context, "answer_count")


def _step(context, index):
    step = context["providerResponse"]["metadata"]["steps"][index]
    status = step["status"]
    reason = step.get("reason") or step.get("error_type") or "; ".join(
        check.get("reason") or "; ".join(check.get("errors", []))
        for check in step["checks"].values())
    return {"pass": status == "PASS", "score": int(status == "PASS"),
            "reason": f"Step {index + 1} {status}. {reason}"}


def check_step_1(output, context):
    return _step(context, 0)


def check_step_2(output, context):
    return _step(context, 1)


def check_step_3(output, context):
    return _step(context, 2)
