"""API setup/cleanup on a marked disposable server, without restarting it."""

from contextlib import contextmanager
from decimal import Decimal
import json
from pathlib import Path
import time
from urllib.parse import quote

from provenance import _output, application_build
from regression import validate_portfolio
from wealthfolio_client import WealthfolioError


ROOT = Path(__file__).resolve().parent
TEST_SERVER_LABEL = "io.wealthfolio.evals"


def require_test_server(client, container):
    if not container:
        raise WealthfolioError("Fixture setup requires an explicit test container")
    application_build(client, container)
    try:
        label = _output(["docker", "inspect", "--format",
                         '{{index .Config.Labels "' + TEST_SERVER_LABEL + '"}}', container])
    except Exception:
        raise WealthfolioError("Cannot verify the disposable test-server label") from None
    if label != "true":
        raise WealthfolioError("Fixture setup is allowed only on a marked disposable test server")


def wait_until(check, *, description, timeout=30):
    deadline = time.monotonic() + timeout
    while True:
        try:
            if check():
                return
        except WealthfolioError:
            pass
        if time.monotonic() >= deadline:
            raise WealthfolioError(f"Timed out waiting for {description}")
        time.sleep(0.25)


def _holdings(client):
    return client.get_json("/api/v1/holdings/query", body={"filter": {"type": "all"}})


def _asset_ids(client):
    return {asset["id"] for asset in client.get_json("/api/v1/assets")}


@contextmanager
def holdings_fixture(client, case, *, container):
    require_test_server(client, container)
    if client.get_json("/api/v1/accounts?includeArchived=true") or _holdings(client):
        raise WealthfolioError("Test portfolio must be empty before fixture setup")
    if client.get_json("/api/v1/ai/threads?limit=1")["threads"]:
        raise WealthfolioError("Test server must have no existing chat threads")
    settings = client.get_json("/api/v1/settings")
    if settings["baseCurrency"] != "EUR" or settings["timezone"] != "UTC":
        raise WealthfolioError("Test server must use EUR and UTC")
    baseline = client.get_json("/api/v1/assets")
    if any(asset.get("kind") != "FX" for asset in baseline):
        raise WealthfolioError("Test server must have no existing non-FX assets")
    baseline_assets = {asset["id"] for asset in baseline}
    fixture = json.loads((ROOT / "datasets" / "holdings_fixture.json").read_text())
    expected = {position["symbol"]: Decimal(position["quantity"]) for position in fixture["positions"]}
    if expected != {symbol: Decimal(quantity) for symbol, quantity in case.expected_holdings.items()}:
        raise WealthfolioError("Fixture positions differ from the eval reference")
    accounts, assets = [], []
    first_thread = len(client.created_thread_ids)
    lifecycle = {"setup": "PENDING", "cleanup": "PENDING", "source": "holdings_fixture.json"}
    try:
        account = client.request_json("/api/v1/accounts", method="POST", body=fixture["account"])
        accounts.append(account["id"])
        positions = []
        for position in fixture["positions"]:
            asset = client.request_json("/api/v1/assets", method="POST", body={
                "kind": "INVESTMENT", "name": position["name"],
                "displayCode": position["symbol"], "instrumentSymbol": position["symbol"],
                "instrumentType": "EQUITY", "quoteMode": "MANUAL", "quoteCcy": position["currency"],
            })
            if asset["id"] in baseline_assets:
                raise WealthfolioError("Fixture asset unexpectedly reuses existing data")
            assets.append(asset["id"])
            positions.append({**position, "assetId": asset["id"], "dataSource": "MANUAL"})
        client.request_json("/api/v1/snapshots", method="POST", body={
            "accountId": account["id"], "snapshotDate": fixture["snapshot_date"],
            "holdings": positions, "cashBalances": fixture["cash_balances"],
        })

        def ready():
            rows = _holdings(client)
            validate_portfolio(rows, case)
            cash = {row["localCurrency"]: Decimal(str(row["quantity"]))
                    for row in rows if row["holdingType"] == "cash"}
            return cash == {currency: Decimal(amount) for currency, amount in fixture["cash_balances"].items()}

        wait_until(ready, description="the reference portfolio")
        lifecycle["setup"] = "PASS"
        yield lifecycle
    finally:
        errors = []
        for path in [*[f"/api/v1/ai/threads/{quote(t, safe='')}" for t in client.created_thread_ids[first_thread:]],
                     *[f"/api/v1/accounts/{quote(a, safe='')}" for a in accounts],
                     *[f"/api/v1/assets/{quote(a, safe='')}" for a in reversed(assets)]]:
            try:
                client.request_json(path, method="DELETE")
            except WealthfolioError:
                errors.append(path.split("/")[3])
        if not errors:
            try:
                wait_until(lambda: not client.get_json("/api/v1/accounts?includeArchived=true")
                           and not _holdings(client) and _asset_ids(client) == baseline_assets
                           and not client.get_json("/api/v1/ai/threads?limit=1")["threads"],
                           description="fixture cleanup")
            except WealthfolioError:
                errors.append("verification")
        lifecycle["cleanup"] = "FAIL" if errors else "PASS"
        if errors:
            raise WealthfolioError("Fixture cleanup failed: " + ", ".join(errors))


def run_seeded_regression(case, *, wealthfolio, container, **kwargs):
    from regression import run_regression
    report = None
    lifecycle = None
    try:
        with holdings_fixture(wealthfolio, case, container=container) as lifecycle:
            report = run_regression(case, wealthfolio=wealthfolio, container=container, **kwargs)
    finally:
        if report is not None:
            report["fixture"] = lifecycle
            path = Path(report["trace_path"]).with_name("report.json")
            path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return report
