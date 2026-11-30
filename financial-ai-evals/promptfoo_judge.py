"""Expose existing human-labeled judge validation as a separate Promptfoo suite."""

import hashlib
import json
import os
from pathlib import Path

from openai import OpenAI

from runner import build_report, load_cases, run_cases
from wealthfolio_client import read_local_key


ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "datasets" / "holdings_examples.json"


def validation_cases():
    return (load_cases(DATASET) + load_cases(ROOT / "datasets" / "cash_examples.json")
            + load_cases(ROOT / "datasets" / "total_examples.json")
            + load_cases(ROOT / "datasets" / "failure_examples.json"))


def create_tests():
    return [{
        "description": case.description or f"{case.id} · expected {case.human_label}",
        "vars": {
            "case_id": case.id,
            "question": case.question,
            "assistant_response": case.assistant_response,
            "human_label": case.human_label,
        },
    } for case in validation_cases()]


def call_api(prompt, options, context):
    try:
        case_id = context["vars"]["case_id"]
        case = next(case for case in validation_cases() if case.id == case_id)
        expected_prompt = f"{case.question}\n\nSaved assistant answer: {case.assistant_response}"
        if prompt != expected_prompt:
            return {"error": "Prompt differs from the saved validation example"}
        model = os.environ["WF_EVAL_JUDGE_MODEL"]
        key = os.getenv("OPENAI_API_KEY") or read_local_key(os.environ["WF_EVAL_URL"])
        with OpenAI(api_key=key, timeout=30.0, max_retries=0) as client:
            # run_cases sends only question, answer and ground truth to the judge.
            # It compares the human label with the returned verdict in Python.
            report = run_cases([case], client=client, model=model)
        row = report["results"][0]
        metadata = {"result": row, "judge_model_requested": model,
                    "prompt_version": row["prompt_version"],
                    "prompt_sha256": row["prompt_sha256"],
                    "provenance": report["provenance"], "history": case.history}
        if row["status"] == "ERROR":
            return {"error": "Judge execution error: " + row["error_type"], "metadata": metadata}
        return {"output": row["verdict"], "metadata": metadata}
    except Exception as exc:
        return {"error": f"Judge validation execution error: {type(exc).__name__}"}


def check_agreement(output, context):
    row = context["providerResponse"]["metadata"]["result"]
    if row["status"] == "ERROR":
        raise RuntimeError("Judge execution error: " + row["error_type"])
    agrees = row["agrees_with_human"]
    return {
        "pass": agrees, "score": int(agrees),
        "reason": f"Human: {row['human_label']}; judge: {row['verdict']}. {row['reason']}",
    }


def save_validation_report(export_path, report_path, *, model):
    """Compute existing precision/recall over this run, excluding execution errors."""
    exported = json.loads(export_path.read_text())
    rows = []
    for result in exported["results"]["results"]:
        metadata = result.get("response", {}).get("metadata", {})
        if "result" in metadata:
            rows.append(metadata["result"])
        else:
            # A provider failure before judging must not disappear from totals.
            rows.append({"case_id": result["vars"]["case_id"],
                         "human_label": result["vars"]["human_label"],
                         "status": "ERROR", "error_type": "ProviderExecutionError"})
    report = build_report(rows, model=model)
    cases = {case.id: case for case in validation_cases()}
    report["rubrics"] = {row["rubric"]: {"prompt_version": row["prompt_version"],
                         "prompt_sha256": row["prompt_sha256"]}
                         for row in rows if "rubric" in row}
    report.pop("prompt_version", None)
    report.pop("prompt_sha256", None)
    report["dataset_sha256"] = hashlib.sha256(json.dumps(
        [cases[row["case_id"]].model_dump() for row in rows], sort_keys=True,
    ).encode()).hexdigest()
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
