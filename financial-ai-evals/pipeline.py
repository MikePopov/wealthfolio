"""Run unit tests, judge calibration and live evals with an owned test server."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from test_server import docker, start

ROOT = Path(__file__).resolve().parent


def execute(args):
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    directory = ROOT / "reports" / "pipeline" / run_id
    directory.mkdir(parents=True)
    summary = {"assistant_model": args.assistant_model, "judge_model": args.judge_model,
               "stages": {}, "links": {}}
    container_id = None
    code = 1

    def command(stage, argv, export=None):
        print(f"Running {stage}", flush=True)
        result = subprocess.run([sys.executable, *argv], cwd=ROOT)
        summary["stages"][stage] = {"status": "PASS" if result.returncode == 0 else "FAIL",
                                     "exit_code": result.returncode}
        if export and export.exists():
            data = json.loads(export.read_text())
            summary["links"][stage] = f"http://127.0.0.1:15500/eval/{data['evalId']}"
        return result.returncode

    try:
        code = command("unit", ["-m", "pytest", "tests/", "-q"])
        if code:
            return code
        # A unique name prevents an existing manually started server from being adopted.
        args.container = "wealthfolio-pipeline-" + run_id.lower()
        container_id = start(args)
        summary["stages"]["server"] = {"status": "PASS", "container": args.container}
        url = f"http://127.0.0.1:{args.port}"
        judge_export = directory / "judge.json"
        code = command("calibration", ["promptfoo_cli.py", "judge",
            "--judge-model", args.judge_model, "--wealthfolio-url", url,
            "--output", str(judge_export)], judge_export)
        if code:
            return code
        live_export = directory / "live.json"
        code = command("live", ["promptfoo_cli.py", "eval",
            "--assistant-model", args.assistant_model, "--judge-model", args.judge_model,
            "--wealthfolio-url", url, "--wealthfolio-container", args.container,
            "--seed-holdings", "--output", str(live_export)], live_export)
        return code
    except KeyboardInterrupt:
        code = 130
        summary["error_type"] = "KeyboardInterrupt"
        return code
    except Exception as exc:
        code = 1
        summary["error_type"] = type(exc).__name__
        return code
    finally:
        if container_id:
            try:
                # Use the ID returned by this invocation, including if the server stopped.
                docker("rm", "-f", container_id)
                summary["stages"]["cleanup"] = {"status": "PASS"}
            except Exception as exc:
                summary["stages"]["cleanup"] = {"status": "ERROR", "error_type": type(exc).__name__}
        for stage in ("unit", "server", "calibration", "live", "cleanup"):
            summary["stages"].setdefault(stage, {"status": "SKIPPED"})
        summary["status"] = "PASS" if code == 0 and summary["stages"]["cleanup"]["status"] == "PASS" else "FAIL"
        (directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"Pipeline {summary['status']}", flush=True)
        for stage, result in summary["stages"].items():
            print(f"  {stage}: {result['status']}", flush=True)
        for stage, link in summary["links"].items():
            print(f"  {stage}: {link}", flush=True)
        print(f"Summary: {directory / 'summary.json'}", flush=True)
        # A cleanup failure must override an otherwise successful return.
        if container_id and summary["stages"]["cleanup"]["status"] == "ERROR":
            return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assistant-model", required=True)
    parser.add_argument("--judge-model", required=True)
    parser.add_argument("--port", type=int, default=18089)
    parser.add_argument("--image", default="wealthfolio/wealthfolio:holdings-count-fix")
    parser.add_argument("--key-source-url", default="http://127.0.0.1:8088")
    return execute(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
