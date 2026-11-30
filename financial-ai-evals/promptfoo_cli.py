"""Run the pinned Promptfoo CLI with local storage and our Python environment."""

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["eval", "judge", "view"])
    parser.add_argument("--wealthfolio-url", default="http://127.0.0.1:8088")
    parser.add_argument("--wealthfolio-container", help="Verify Docker build identity for live evals")
    parser.add_argument("--seed-holdings", action="store_true", help="API setup/cleanup on a disposable test server")
    parser.add_argument("--assistant-model")
    parser.add_argument("--judge-model")
    parser.add_argument("--output", type=Path, help="Export this run to an explicit JSON path")
    parser.add_argument("--port", type=int, default=15500)
    args = parser.parse_args()
    if args.command == "eval" and (not args.assistant_model or not args.judge_model):
        parser.error("eval requires --assistant-model and --judge-model")
    if args.command == "judge" and not args.judge_model:
        parser.error("judge requires --judge-model")
    if args.wealthfolio_container and args.command != "eval":
        parser.error("--wealthfolio-container applies only to live assistant evals")
    if args.seed_holdings and (args.command != "eval" or not args.wealthfolio_container):
        parser.error("--seed-holdings requires eval and --wealthfolio-container")
    cli = ROOT / "promptfoo" / "node_modules" / ".bin" / "promptfoo"
    if not cli.exists():
        parser.error("Install the viewer first: npm --prefix promptfoo ci")
    storage = ROOT / "reports" / "promptfoo"
    storage.mkdir(parents=True, exist_ok=True)
    env = {**os.environ,
           "PROMPTFOO_CONFIG_DIR": str(storage),
           "PROMPTFOO_DISABLE_TELEMETRY": "1", "PROMPTFOO_DISABLE_UPDATE": "1",
           "PROMPTFOO_PYTHON": sys.executable,
           "WF_EVAL_URL": args.wealthfolio_url}
    if args.command in {"eval", "judge"}:
        env.pop("WF_EVAL_SEED_HOLDINGS", None)
        if args.seed_holdings:
            env["WF_EVAL_SEED_HOLDINGS"] = "1"
        env.pop("WF_EVAL_CONTAINER", None)
        if args.wealthfolio_container:
            env["WF_EVAL_CONTAINER"] = args.wealthfolio_container
        env["WF_EVAL_JUDGE_MODEL"] = args.judge_model
        if args.command == "eval":
            env["WF_EVAL_ASSISTANT_MODEL"] = args.assistant_model
            config = "promptfoo/promptfooconfig.yaml"
            export_path = storage / "latest.json"
        else:
            config = "promptfoo/judge-validation.yaml"
            run_dir = ROOT / "reports" / "judge_validation" / (
                datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
            )
            run_dir.mkdir(parents=True)
            export_path = run_dir / "promptfoo.json"
        if args.output:
            export_path = args.output.resolve()
            export_path.parent.mkdir(parents=True, exist_ok=True)
        command = ["eval", "--config", config, "--no-cache",
                   "--max-concurrency", "1", "--output", str(export_path)]
        executable = [str(cli)]
    else:
        command = ["view", "--no", "--port", str(args.port)]
        executable = ["node", "--require", str(ROOT / "promptfoo" / "loopback.cjs"), str(cli)]
    code = subprocess.call([*executable, *command], cwd=ROOT, env=env)
    if args.command == "judge" and export_path.exists():
        from promptfoo_judge import save_validation_report
        report_path = export_path.with_name("report.json")
        save_validation_report(export_path, report_path, model=args.judge_model)
        print(f"Judge validation metrics: {report_path}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
