"""Isolation guarantees for API fixture setup, partial failures and cleanup."""

from unittest.mock import Mock

import pytest

import scenario_fixture as fixtures
from promptfoo_adapter import load_case
from wealthfolio_client import WealthfolioError


class FakeServer:
    def __init__(self):
        self.accounts = {}
        self.assets = {"baseline-fx": {"id": "baseline-fx", "kind": "FX"}}
        self.rows = []
        self.threads = []
        self.created_thread_ids = []
        self.fail_asset = False
        self.fail_cleanup = False

    def get_json(self, path, body=None):
        if path.startswith("/api/v1/accounts"):
            return list(self.accounts.values())
        if path == "/api/v1/assets":
            return list(self.assets.values())
        if path == "/api/v1/holdings/query":
            return self.rows
        if path.startswith("/api/v1/ai/threads"):
            return {"threads": self.threads}
        if path == "/api/v1/settings":
            return {"baseCurrency": "EUR", "timezone": "UTC"}
        raise AssertionError(path)

    def request_json(self, path, method, body=None):
        if path == "/api/v1/accounts":
            self.accounts["account"] = {"id": "account"}
            return self.accounts["account"]
        if path == "/api/v1/assets":
            if self.fail_asset and len(self.assets) > 1:
                raise WealthfolioError("Simulated asset setup error")
            asset = {**body, "id": body["instrumentSymbol"]}
            self.assets[asset["id"]] = asset
            return asset
        if path == "/api/v1/snapshots":
            self.rows = [{"holdingType": "security", "instrument": {"symbol": row["symbol"]},
                          "quantity": row["quantity"]} for row in body["holdings"]]
            self.rows += [{"holdingType": "cash", "localCurrency": currency, "quantity": amount}
                          for currency, amount in body["cashBalances"].items()]
            return None
        assert method == "DELETE"
        if "/accounts/" in path:
            if self.fail_cleanup:
                raise WealthfolioError("Simulated cleanup error")
            self.accounts.pop(path.rsplit("/", 1)[1])
            self.rows = []
        elif "/assets/" in path:
            self.assets.pop(path.rsplit("/", 1)[1])
        elif "/threads/" in path:
            self.threads.remove(path.rsplit("/", 1)[1])
        else:
            raise AssertionError(path)


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(fixtures, "require_test_server", lambda *args: None)
    return FakeServer()


def test_two_scenarios_share_server_but_not_portfolio_or_chat_data(server):
    for _ in range(2):
        with fixtures.holdings_fixture(server, load_case(), container="test") as state:
            assert len(server.rows) == 6
            server.threads.append("owned-thread")
            server.created_thread_ids.append("owned-thread")
        assert state == {"setup": "PASS", "cleanup": "PASS", "source": "holdings_fixture.json"}
        assert not server.accounts and not server.rows and not server.threads
        assert set(server.assets) == {"baseline-fx"}


def test_partial_setup_cleans_only_created_records(server):
    server.fail_asset = True
    with pytest.raises(WealthfolioError, match="asset setup"):
        with fixtures.holdings_fixture(server, load_case(), container="test"):
            pytest.fail("Incomplete setup must not run the scenario")
    assert not server.accounts and set(server.assets) == {"baseline-fx"}


def test_scenario_exception_still_cleans_data(server):
    with pytest.raises(ValueError, match="scenario failed"):
        with fixtures.holdings_fixture(server, load_case(), container="test"):
            raise ValueError("scenario failed")
    assert not server.accounts and not server.rows and set(server.assets) == {"baseline-fx"}


def test_cleanup_error_is_not_silently_treated_as_success(server):
    with pytest.raises(WealthfolioError, match="cleanup failed"):
        with fixtures.holdings_fixture(server, load_case(), container="test") as state:
            server.fail_cleanup = True
    assert state["cleanup"] == "FAIL"


def test_existing_portfolio_is_not_modified(server):
    server.accounts["existing"] = {"id": "existing"}
    with pytest.raises(WealthfolioError, match="must be empty"):
        with fixtures.holdings_fixture(server, load_case(), container="test"):
            pytest.fail("Existing data must be preserved")
    assert server.accounts == {"existing": {"id": "existing"}}


def test_leftover_assets_are_not_accepted_as_baseline(server):
    server.assets["leftover"] = {"id": "leftover", "kind": "INVESTMENT"}
    with pytest.raises(WealthfolioError, match="non-FX assets"):
        with fixtures.holdings_fixture(server, load_case(), container="test"):
            pytest.fail("Leaked assets must prevent the next scenario")
    assert "leftover" in server.assets and not server.accounts


def test_unmarked_server_is_rejected_before_mutation(monkeypatch):
    client = Mock()
    monkeypatch.setattr(fixtures, "application_build", Mock())
    monkeypatch.setattr(fixtures, "_output", Mock(return_value=""))
    with pytest.raises(WealthfolioError, match="marked disposable"):
        with fixtures.holdings_fixture(client, load_case(), container="wealthfolio"):
            pytest.fail("Normal app must not be seeded")
    client.request_json.assert_not_called()
