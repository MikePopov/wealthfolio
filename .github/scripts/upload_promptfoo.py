"""Upload saved Promptfoo exports to the authenticated self-hosted viewer."""

import argparse
import base64
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def upload(reports):
    origin = os.environ["PROMPTFOO_REPORT_URL"].rstrip("/")
    parsed = urlsplit(origin)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        raise ValueError("Viewer URL must be an HTTPS origin")
    credentials = f'{os.environ["PROMPTFOO_REPORT_USER"]}:{os.environ["PROMPTFOO_REPORT_PASSWORD"]}'
    auth = base64.b64encode(credentials.encode()).decode()
    opener = build_opener(NoRedirect())
    links = []
    for path in sorted(reports.rglob("summary.json")):
        for name in ("judge", "live"):
            source = path.with_name(name + ".json")
            if not source.exists():
                continue
            data = json.loads(source.read_text())
            payload = {"results": data["results"]["results"], "config": data["config"],
                       "prompts": data["results"]["prompts"], "vars": data.get("vars", []),
                       "createdAt": data["results"]["timestamp"]}
            request = Request(origin + "/api/eval", data=json.dumps(payload).encode(),
                              headers={"Content-Type": "application/json",
                                       "Authorization": "Basic " + auth}, method="POST")
            with opener.open(request, timeout=60) as response:
                result = json.load(response)
            link = origin + "/eval/" + result["id"]
            links.append({"export": name, "source_eval_id": data["evalId"], "url": link})
            print(f"{name}: {link}", flush=True)
    (reports / "hosted-links.json").write_text(json.dumps(links, indent=2) + "\n")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a") as output:
            output.write("\n## Promptfoo viewer\n\n")
            for row in links:
                output.write(f"- [{row['export']}]({row['url']})\n")
    return links


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True)
    args = parser.parse_args()
    try:
        upload(args.reports)
    except Exception as exc:
        # HTTP exceptions can contain request/configuration details.
        raise SystemExit("Promptfoo upload failed: " + type(exc).__name__)
