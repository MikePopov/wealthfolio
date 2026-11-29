"""Identify eval source and the running application without reading secrets."""

import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

from wealthfolio_client import WealthfolioError


ROOT = Path(__file__).resolve().parent


def _output(args):
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True,
                          text=True, timeout=10).stdout.strip()


def eval_revision():
    try:
        revision = _output(["git", "rev-parse", "HEAD"])
        dirty = bool(_output(["git", "status", "--porcelain", "--untracked-files=all", "--", "."]))
        return {"revision": revision, "dirty": dirty}
    except (OSError, subprocess.SubprocessError):
        return {"revision": None, "dirty": None, "status": "unavailable"}


def application_build(wealthfolio, container=None):
    result = {"url": wealthfolio.origin, "version": None,
              "revision": None, "revision_source": None, "docker": None}
    try:
        info = wealthfolio.get_json("/api/v1/app/info")
        if isinstance(info, dict) and isinstance(info.get("version"), str):
            result["version"] = info["version"]
    except WealthfolioError:
        pass
    if not container:
        return result
    # Deliberately select fields; a complete inspect includes secret environment values.
    template = ('{"image_id":{{json .Image}},"image_ref":{{json .Config.Image}},'
                '"ports":{{json .NetworkSettings.Ports}},"running":{{json .State.Running}}}')
    try:
        state = json.loads(_output(["docker", "inspect", "--format", template, container]))
        target = urlsplit(wealthfolio.origin)
        bindings = [binding for port, group in (state["ports"] or {}).items()
                    if port == "8088/tcp" for binding in (group or [])]
        if not state["running"] or not any(
            binding["HostPort"] == str(target.port or 80)
            and binding["HostIp"] in ({"127.0.0.1", "0.0.0.0"} if target.hostname in {"127.0.0.1", "localhost"} else {"::1", "::"})
            for binding in bindings
        ):
            raise WealthfolioError("Container is not running on the eval URL's published port")
        labels_template = (
            '{"version":{{json (index .Config.Labels "org.opencontainers.image.version")}},'
            '"revision":{{json (index .Config.Labels "org.opencontainers.image.revision")}}}'
        )
        labels = json.loads(_output(["docker", "image", "inspect", "--format",
                                    labels_template, state["image_id"]]))
        result["revision"] = labels["revision"] or None
        result["revision_source"] = "oci-label" if result["revision"] else None
        result["docker"] = {"container": container, "image_id": state["image_id"],
                            "image_ref": state["image_ref"],
                            "label_version": labels["version"] or None}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise WealthfolioError("Cannot verify the requested Docker build identity") from None
    return result
