"""Check local key access boundaries without opening any network connections."""

import io
import json
from unittest.mock import Mock

import pytest

from wealthfolio_client import WealthfolioError, read_local_key


@pytest.mark.parametrize("url", [
    "https://example.com", "http://example.com", "http://localhost/api",
    "http://user:password@localhost", "http://localhost?secret=value",
])
def test_key_source_rejects_nonlocal_or_nonorigin_urls(monkeypatch, url):
    opener = Mock()
    monkeypatch.setattr("wealthfolio_client.build_opener", opener)
    with pytest.raises(WealthfolioError, match="HTTP loopback origin"):
        read_local_key(url)
    opener.assert_not_called()


def test_disabled_provider_does_not_read_key(monkeypatch):
    opener = Mock()
    opener.open.return_value = io.StringIO(json.dumps({
        "providers": [{"id": "openai", "enabled": False, "hasApiKey": True}],
    }))
    monkeypatch.setattr("wealthfolio_client.build_opener", Mock(return_value=opener))
    with pytest.raises(WealthfolioError, match="must be enabled"):
        read_local_key("http://127.0.0.1:8088")
    assert opener.open.call_count == 1


def test_key_is_read_from_existing_local_api(monkeypatch):
    opener = Mock()
    opener.open.side_effect = [
        io.StringIO(json.dumps({
            "providers": [{"id": "openai", "enabled": True, "hasApiKey": True}],
        })),
        io.StringIO(json.dumps("fake-test-key")),
    ]
    monkeypatch.setattr("wealthfolio_client.build_opener", Mock(return_value=opener))
    assert read_local_key("http://127.0.0.1:8088") == "fake-test-key"
    assert opener.open.call_args.args[0].full_url == (
        "http://127.0.0.1:8088/api/v1/secrets?secretKey=ai_openai"
    )


def test_key_access_errors_do_not_include_exception_contents(monkeypatch):
    opener = Mock()
    opener.open.side_effect = OSError("sensitive-provider-message")
    monkeypatch.setattr("wealthfolio_client.build_opener", Mock(return_value=opener))
    with pytest.raises(WealthfolioError) as error:
        read_local_key("http://127.0.0.1:8088")
    assert str(error.value) == "Local API error: OSError"
