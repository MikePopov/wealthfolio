"""Run the holdings judge against a labeled JSON dataset and write a report."""

import argparse
import hashlib
import json
import os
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


def load_cases(path: Path) -> list[GoldenCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("Dataset must be a nonempty JSON array")
    cases = [GoldenCase.model_validate(row) for row in raw]
    if len({case.id for case in cases}) != len(cases):
        raise ValueError("Dataset case IDs must be unique")
    return cases


def run_cases(cases: list[GoldenCase], *, client: OpenAI, model: str) -> dict:
    results = []
    for case in cases:
        row = {"case_id": case.id, "human_label": case.human_label}
        try:
            result = judge_holdings(
                case.question, case.assistant_response, case.ground_truth,
                client=client, model=model,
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--model", default=os.getenv("OPENAI_MODEL"))
    parser.add_argument("--report", type=Path, default=Path("reports/holdings_judge.json"))
    args = parser.parse_args()
    try:
        cases = load_cases(args.dataset)
    except (OSError, ValueError) as exc:
        parser.error(f"Invalid dataset: {exc}")
    if not os.getenv("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY in the environment (not in source code)")
    if not args.model:
        parser.error("Specify --model or set OPENAI_MODEL")

    # Explicit bounded API calls; no extra runner-level retry mechanism.
    with OpenAI(timeout=30.0, max_retries=0) as client:
        report = run_cases(cases, client=client, model=args.model)
    report["dataset_sha256"] = hashlib.sha256(
        json.dumps([case.model_dump() for case in cases], sort_keys=True).encode()
    ).hexdigest()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"total": report["total"], "errors": report["errors"],
                      "metrics": report["metrics"]}, indent=2))
    print(f"Report: {args.report}")
    if report["errors"]:
        return 2
    return 1 if any(not row["agrees_with_human"] for row in report["results"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
