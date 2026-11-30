"""Write a GitHub summary from the pipeline report, including unsuccessful runs."""

import json
import os
from pathlib import Path

reports = sorted(Path("financial-ai-evals/reports/pipeline").glob("*/summary.json"))
lines = ["## Financial AI evals", "",
         f"Application revision `{os.environ['APPLICATION_REF']}`", ""]
if reports:
    summary = json.loads(reports[-1].read_text())
    lines.extend([f"Pipeline **{summary['status']}**", "", "| Stage | Result |", "| --- | --- |"])
    lines.extend(f"| {name} | {row['status']} |" for name, row in summary["stages"].items())
    lines.extend(["", "Download the workflow artifact for JSON reports and original traces.",
                  "Hosted reports and run history: https://mikepopov.github.io/wealthfolio/"])
else:
    lines.append("The pipeline did not produce a summary. Check setup and build logs.")
with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as output:
    output.write("\n".join(lines) + "\n")
