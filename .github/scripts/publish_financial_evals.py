"""Publish saved eval exports as static Promptfoo HTML with a run history."""

import argparse
from html import escape
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def publish(reports, site, run_id):
    summaries = list(reports.rglob("summary.json"))
    if len(summaries) != 1:
        raise ValueError("Expected exactly one pipeline summary")
    summary_path = summaries[0]
    summary = json.loads(summary_path.read_text())
    target = site / "runs" / run_id
    target.mkdir(parents=True, exist_ok=True)
    cli = ROOT / "financial-ai-evals/promptfoo/node_modules/.bin/promptfoo"
    exports = {}
    revision = "unknown"
    with tempfile.TemporaryDirectory() as database:
        env = {**os.environ, "PROMPTFOO_CONFIG_DIR": database,
               "PROMPTFOO_DISABLE_TELEMETRY": "1", "PROMPTFOO_DISABLE_UPDATE": "1"}
        for name in ("judge", "live"):
            source = summary_path.with_name(name + ".json")
            if not source.exists():
                continue
            data = json.loads(source.read_text())
            subprocess.run([str(cli), "import", str(source.resolve())], env=env, check=True)
            subprocess.run([str(cli), "export", "eval", data["evalId"],
                            "--output", str((target / (name + ".html")).resolve())],
                           env=env, check=True)
            exports[name] = f"runs/{run_id}/{name}.html"
            if name == "live":
                rows = data["results"]["results"]
                if rows:
                    revision = rows[0].get("response", {}).get("metadata", {}).get(
                        "provenance", {}).get("application", {}).get("revision") or "unknown"
    history_path = site / "history.json"
    history = json.loads(history_path.read_text()) if history_path.exists() else []
    history = [row for row in history if row["run_id"] != run_id]
    history.append({"run_id": run_id, "status": summary["status"],
                    "revision": revision, "exports": exports})
    history.sort(key=lambda row: int(row["run_id"].split("-")[0]), reverse=True)
    history_path.write_text(json.dumps(history, indent=2) + "\n")
    rows = []
    for row in history:
        links = " · ".join(f'<a href="{escape(path, quote=True)}">{escape(name)}</a>'
                           for name, path in row["exports"].items())
        github = f'https://github.com/MikePopov/wealthfolio/actions/runs/{row["run_id"].split("-")[0]}'
        rows.append(f'<tr><td><a href="{github}">{escape(row["run_id"])}</a></td>'
                    f'<td class="{row["status"].lower()}">{escape(row["status"])}</td>'
                    f'<td><code>{escape(row["revision"][:12])}</code></td><td>{links}</td></tr>')
    (site / ".nojekyll").touch()
    (site / "index.html").write_text("""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Wealthfolio eval reports</title>
<style>body{font-family:system-ui,sans-serif;max-width:1100px;margin:48px auto;padding:0 20px;color:#192838;background:#f7f9fc}
h1{font-size:30px}table{width:100%;border-collapse:collapse;background:white}
th,td{text-align:start;padding:18px;border-bottom:1px solid #dfe5ec}a{color:#145ac4}
.pass{color:#17643e;font-weight:700}.fail{color:#af2938;font-weight:700}
@media(max-width:600px){th,td{padding:10px;font-size:13px}}</style>
<h1>Wealthfolio eval reports</h1>
<p>Evaluation results on synthetic portfolios. Open a run for CI logs and downloadable traces.</p>
<div style="overflow:auto"><table><thead><tr><th>GitHub run</th><th>Result</th><th>Application</th><th>Reports</th></tr></thead>
<tbody>""" + "".join(rows) + "</tbody></table></div></html>")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if not all(part.isdigit() for part in args.run_id.split("-")):
        parser.error("run-id must contain numeric run ID and optional attempt")
    publish(args.reports, args.site, args.run_id)
