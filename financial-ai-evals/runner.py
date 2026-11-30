"""Run the holdings judge against a labeled JSON dataset and write a report."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from openai import OpenAI, OpenAIError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evaluators.holdings_judge import (
    GroundTruth, JUDGE_INSTRUCTIONS, PROMPT_VERSION, JudgeError, judge_holdings,
)
from metrics import calculate_metrics
from provenance import eval_revision


class GoldenCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(min_length=1)
    description: str | None = Field(default=None, min_length=1)
    question: str = Field(min_length=1)
    assistant_response: str
    ground_truth: GroundTruth
    human_label: Literal["PASS", "FAIL"]
    rubric: Literal["holdings", "cash", "total", "failure"] = "holdings"
    history: list[dict[str, str]] | None = None


def load_cases(path: Path) -> list[GoldenCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("Dataset must be a nonempty JSON array")
    cases = [GoldenCase.model_validate(row) for row in raw]
    if len({case.id for case in cases}) != len(cases):
        raise ValueError("Dataset case IDs must be unique")
    return cases


def run_cases(cases: list[GoldenCase], *, client: OpenAI, model: str) -> dict:
    from evaluators.cash import CASH_INSTRUCTIONS
    from evaluators.total import TOTAL_INSTRUCTIONS
    from evaluators.failure import INSTRUCTIONS as FAILURE_INSTRUCTIONS
    results = []
    for case in cases:
        instructions = {"cash": CASH_INSTRUCTIONS, "total": TOTAL_INSTRUCTIONS, "failure": FAILURE_INSTRUCTIONS}.get(case.rubric, JUDGE_INSTRUCTIONS)
        row = {"case_id": case.id, "human_label": case.human_label,
               "rubric": case.rubric,
               "prompt_version": {"cash": "cash-count-v1", "total": "total-count-v2", "failure": "holdings-failure-v2"}.get(case.rubric, PROMPT_VERSION),
               "prompt_sha256": hashlib.sha256(instructions.encode()).hexdigest()}
        try:
            result = judge_holdings(
                case.question, case.assistant_response, case.ground_truth,
                client=client, model=model, instructions=instructions,
                **({"history": case.history} if case.history is not None else {}),
            )
        except (OpenAIError, JudgeError, ValidationError) as exc:
            # Do not persist exception messages: provider errors may contain input.
            row.update(status="ERROR", error_type=type(exc).__name__)
        else:
            row.update(
                status="OK", **result.model_dump(),
                agrees_with_human=result.verdict == case.human_label,
            )
        results.append(row)
    return build_report(results, model=model)


def build_report(results: list[dict], *, model: str) -> dict:
    """Summarize completed case results for the CLI and pytest entry points."""
    pairs = [(row["human_label"], row["verdict"])
             for row in results if row["status"] == "OK"]
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model_requested": model,
        "prompt_version": PROMPT_VERSION,
        "prompt_sha256": hashlib.sha256(JUDGE_INSTRUCTIONS.encode()).hexdigest(),
        "total": len(results),
        "errors": len(results) - len(pairs),
        "metrics": calculate_metrics(pairs),
        "results": results,
        "provenance": {"eval_framework": eval_revision()},
    }
