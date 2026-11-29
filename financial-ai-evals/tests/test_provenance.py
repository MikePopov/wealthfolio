"""Distinguish the running image from checkout state; never inspect secrets."""

import json
import subprocess
from unittest.mock import Mock

import pytest

import provenance
from wealthfolio_client import WealthfolioError


def test_eval_revision_records_dirty_state(monkeypatch):
    output = Mock(side_effect=["eval-commit", " M runner.py"])
    monkeypatch.setattr(provenance, "_output", output)
    assert provenance.eval_revision() == {"revision": "eval-commit", "dirty": True}
    assert output.call_args.args[0][-2:] == ["--", "."]


def test_missing_git_is_explicitly_unknown(monkeypatch):
    monkeypatch.setattr(provenance, "_output", Mock(side_effect=FileNotFoundError()))
    result = provenance.eval_revision()
    assert result["revision"] is None and result["dirty"] is None
    assert result["status"] == "unavailable"


@pytest.mark.parametrize("url", ["http://127.0.0.1:8088", "http://localhost:8088"])
def test_image_revision_comes_from_running_image_not_checkout(monkeypatch, url):
    client = Mock(origin=url)
    client.get_json.return_value = {"version": "3.13.1", "dbPath": "private-path"}
    state = {"image_id": "sha256:running-image", "image_ref": "wealthfolio:fix",
             "running": True,
             "ports": {"8088/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8088"}]}}
    output = Mock(side_effect=[json.dumps(state),
                              json.dumps({"version": "3.13.1", "revision": "image-commit"})])
    monkeypatch.setattr(provenance, "_output", output)
    result = provenance.application_build(client, "wealthfolio")
    assert result["revision"] == "image-commit" and result["revision_source"] == "oci-label"
    assert result["docker"]["image_id"] == "sha256:running-image"
    assert "private-path" not in str(result)
    for call in output.call_args_list:
        assert ".Env" not in str(call) and "{{json .}}" not in str(call)
    assert output.call_args.args[0][-1] == "sha256:running-image"


@pytest.mark.parametrize("ports", [
    {"8088/tcp": [{"HostIp": "127.0.0.1", "HostPort": "9999"}]},
    {"8088/udp": [{"HostIp": "127.0.0.1", "HostPort": "8088"}]},
])
def test_wrong_container_port_is_rejected_before_image_lookup(monkeypatch, ports):
    client = Mock(origin="http://127.0.0.1:8088")
    client.get_json.return_value = {"version": "3.13.1"}
    output = Mock(return_value=json.dumps({"running": True, "ports": ports}))
    monkeypatch.setattr(provenance, "_output", output)
    with pytest.raises(WealthfolioError, match="published port"):
        provenance.application_build(client, "wrong-app")
    output.assert_called_once()


def test_non_docker_run_does_not_guess_revision_or_call_docker(monkeypatch):
    client = Mock(origin="http://127.0.0.1:8088")
    client.get_json.side_effect = WealthfolioError("No app info")
    output = Mock()
    monkeypatch.setattr(provenance, "_output", output)
    result = provenance.application_build(client)
    assert result["version"] is None and result["revision"] is None and result["docker"] is None
    output.assert_not_called()


def test_docker_error_does_not_expose_process_output(monkeypatch):
    client = Mock(origin="http://127.0.0.1:8088")
    output = Mock(side_effect=subprocess.CalledProcessError(1, "docker", stderr="private-error"))
    monkeypatch.setattr(provenance, "_output", output)
    with pytest.raises(WealthfolioError) as error:
        provenance.application_build(client, "wealthfolio")
    assert "private-error" not in str(error.value)


def test_ipv6_container_does_not_authorize_ipv4_target(monkeypatch):
    client = Mock(origin="http://127.0.0.1:18088")
    monkeypatch.setattr(provenance, "_output", Mock(return_value=json.dumps({
        "running": True, "ports": {"8088/tcp": [{"HostIp": "::1", "HostPort": "18088"}]},
    })))
    with pytest.raises(WealthfolioError, match="published port"):
        provenance.application_build(client, "test")
