"""Small loopback-only client for existing Wealthfolio APIs used by live evals."""

import json
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


OPENAI_SECRET_KEY = "ai_openai"


class WealthfolioError(RuntimeError):
    """An execution/configuration error, not an assistant quality verdict."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class WealthfolioClient:
    def __init__(self, base_url):
        url = urlsplit(base_url)
        if (url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"}
                or url.username or url.password or url.path not in {"", "/"}
                or url.query or url.fragment):
            raise WealthfolioError("Wealthfolio URL must be an HTTP loopback origin")
        self.origin = base_url.rstrip("/")
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.created_thread_ids = []

    def get_json(self, path, *, body=None):
        return self.request_json(path, method="GET" if body is None else "POST", body=body)

    def request_json(self, path, *, method, body=None):
        request = Request(
            self.origin + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with self.opener.open(request, timeout=15) as response:
                content = response.read()
                return json.loads(content) if content else None
        except Exception as exc:
            raise WealthfolioError(f"Local API error: {type(exc).__name__}") from None

    def require_provider(self, provider_id):
        data = self.get_json("/api/v1/ai/providers")
        providers = data.get("providers", []) if isinstance(data, dict) else []
        for provider in providers:
            if provider.get("id") == provider_id:
                if provider.get("enabled") is True and provider.get("hasApiKey") is True:
                    return provider
                break
        raise WealthfolioError("Provider must be enabled with a saved API key")

    def read_openai_key(self):
        self.require_provider("openai")
        query = urlencode({"secretKey": OPENAI_SECRET_KEY})
        key = self.get_json(f"/api/v1/secrets?{query}")
        if not isinstance(key, str) or not key.strip():
            raise WealthfolioError("Wealthfolio returned no usable OpenAI key")
        return key

    def stream_chat(self, request_body, trace_path: Path):
        """Create a new chat and save its NDJSON events, including partial failures."""
        request = Request(
            self.origin + "/api/v1/ai/chat/stream",
            data=json.dumps(request_body).encode(),
            headers={"Content-Type": "application/json", "Accept": "application/x-ndjson"},
        )
        events = []
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with trace_path.open("w", encoding="utf-8") as trace:
                with self.opener.open(request, timeout=120) as response:
                    for raw in response:
                        line = raw.decode("utf-8")
                        if not line.strip():
                            continue
                        trace.write(line if line.endswith("\n") else line + "\n")
                        event = json.loads(line)
                        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                            raise WealthfolioError("Invalid stream event")
                        events.append(event)
                        if len(events) == 1 and event["type"] == "system":
                            thread_id = event.get("threadId")
                            if isinstance(thread_id, str) and thread_id and thread_id not in self.created_thread_ids:
                                self.created_thread_ids.append(thread_id)
                        if event["type"] == "error":
                            raise WealthfolioError("Assistant stream returned an error event")
                        if event["type"] == "done":
                            run = validate_completed_trace(events)
                            if request_body.get("threadId", run["thread_id"]) != run["thread_id"]:
                                raise WealthfolioError("Response thread differs from requested thread")
                            return run
        except WealthfolioError:
            raise
        except Exception as exc:
            raise WealthfolioError(f"Chat execution error: {type(exc).__name__}") from None
        raise WealthfolioError("Assistant stream ended without a done event")


def read_local_key(base_url):
    return WealthfolioClient(base_url).read_openai_key()


def validate_completed_trace(events):
    if not events or events[0].get("type") != "system":
        raise WealthfolioError("Missing initial system event")
    identity = (events[0].get("threadId"), events[0].get("runId"))
    if not all(isinstance(value, str) and value for value in identity):
        raise WealthfolioError("Missing stream identifiers")
    if any((event.get("threadId"), event.get("runId")) != identity for event in events):
        raise WealthfolioError("Stream mixes different runs or threads")
    done = events[-1]
    if done.get("type") != "done":
        raise WealthfolioError("Assistant stream ended without a done event")
    content = done.get("message", {}).get("content", {})
    if not isinstance(content, dict) or content.get("truncated"):
        raise WealthfolioError("Missing or truncated final message")
    parts = content.get("parts")
    if not isinstance(parts, list) or any(not isinstance(part, dict) for part in parts):
        raise WealthfolioError("Invalid final message parts")
    text = "".join(part.get("content", "") for part in parts if part.get("type") == "text")
    if not text.strip():
        raise WealthfolioError("Missing final assistant text")
    return {"events": events, "answer": text, "thread_id": identity[0], "run_id": identity[1]}
