"""Start one disposable Wealthfolio server for sequential API-seeded evals."""

import argparse
import base64
import os
from pathlib import Path
import subprocess

from scenario_fixture import TEST_SERVER_LABEL, require_test_server, wait_until
from wealthfolio_client import OPENAI_SECRET_KEY, WealthfolioClient, WealthfolioError, read_local_key


ROOT = Path(__file__).resolve().parent


def docker(*args, input=None):
    result = subprocess.run(["docker", *args], input=input, capture_output=True,
                            text=True, timeout=90)
    if result.returncode:
        raise WealthfolioError("Test-server Docker operation failed: " + args[0])
    return result.stdout.strip()


def start(args):
    key = os.getenv("OPENAI_API_KEY") or read_local_key(args.key_source_url)
    secret = base64.b64encode(os.urandom(32)).decode()
    fixture_path = ROOT.parent / "e2e" / "fixtures" / "quotes"
    environment = {
        "WF_SECRET_KEY": secret, "WF_DB_REQUIRE_ENCRYPTION": "true",
        "WF_DATA_DIR": "/data", "WF_DB_PATH": "/data/app.db",
        "WF_SECRET_FILE": "/data/vault.bin", "WF_LISTEN_ADDR": "0.0.0.0:8088",
        "WF_AUTH_REQUIRED": "false", "WF_STATIC_DIR": "/app/dist",
        "WEALTHFOLIO_E2E": "1", "WEALTHFOLIO_FIXTURE_DIR": "/fixtures",
        "WEALTHFOLIO_FIXTURE_AS_OF": "2026-05-12", "RUST_LOG": "error",
    }
    container_id = docker("run", "-d", "--name", args.container,
           "--label", TEST_SERVER_LABEL + "=true", "--read-only",
           "--tmpfs", "/data:rw,uid=1000,gid=1000,mode=0700", "--tmpfs", "/tmp:size=64M",
           "--security-opt", "no-new-privileges:true", "--env-file", "/dev/stdin",
           "--mount", f"type=bind,source={fixture_path},target=/fixtures,readonly",
           "-p", f"127.0.0.1:{args.port}:8088", args.image,
           input="\n".join(f"{key}={value}" for key, value in environment.items()) + "\n")
    try:
        client = WealthfolioClient(f"http://127.0.0.1:{args.port}")
        wait_until(lambda: isinstance(client.get_json("/api/v1/settings"), dict),
                   description="the test server", timeout=60)
        client.request_json("/api/v1/settings", method="PUT", body={
            "language": "en", "baseCurrency": "EUR", "timezone": "UTC", "theme": "light",
            "onboardingCompleted": True, "autoUpdateCheckEnabled": False,
        })
        client.request_json("/api/v1/exchange-rates", method="POST", body={
            "fromCurrency": "USD", "toCurrency": "EUR", "rate": 0.9, "source": "MANUAL",
        })
        client.request_json("/api/v1/secrets", method="POST", body={"secretKey": OPENAI_SECRET_KEY, "secret": key})
        client.request_json("/api/v1/ai/providers/settings", method="PUT",
                            body={"providerId": "openai", "enabled": True})
        client.require_provider("openai")
        print(f"Test server ready: {client.origin} (container {args.container})")
        print("Encrypted disposable data stays in memory; keep this server running across scenarios.")
    except BaseException:
        docker("rm", "-f", container_id)
        raise
    return container_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["start", "stop"])
    parser.add_argument("--container", default="wealthfolio-evals")
    parser.add_argument("--port", type=int, default=18088)
    parser.add_argument("--image", default="wealthfolio/wealthfolio:holdings-count-fix")
    parser.add_argument("--key-source-url", default="http://127.0.0.1:8088")
    args = parser.parse_args()
    try:
        if args.command == "start":
            start(args)
        else:
            require_test_server(WealthfolioClient(f"http://127.0.0.1:{args.port}"), args.container)
            docker("stop", args.container)
            docker("rm", args.container)
            print("Stopped and removed the disposable test server")
    except Exception as exc:
        parser.exit(1, f"Test-server operation failed: {type(exc).__name__}\n")


if __name__ == "__main__":
    main()
