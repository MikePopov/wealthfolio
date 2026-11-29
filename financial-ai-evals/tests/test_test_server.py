from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import test_server
from wealthfolio_client import WealthfolioError


def test_failed_initialization_removes_created_container(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    docker = Mock(return_value="created-container-id")
    monkeypatch.setattr(test_server, "docker", docker)
    client = Mock()
    client.get_json.return_value = {}
    client.request_json.side_effect = WealthfolioError("Setup failed")
    monkeypatch.setattr(test_server, "WealthfolioClient", Mock(return_value=client))
    args = SimpleNamespace(container="test", port=18088, image="test-image")
    with pytest.raises(WealthfolioError, match="Setup failed"):
        test_server.start(args)
    assert docker.call_args.args == ("rm", "-f", "created-container-id")
