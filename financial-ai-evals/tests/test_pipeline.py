import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import pipeline


@pytest.mark.parametrize("codes,cleanup_fails,expected", [
    ([0, 0, 0], False, 0), ([1], False, 1),
    ([0, 1], False, 1), ([0, 0, 1], False, 1),
    ([0, 0, 0], True, 1),
])
def test_pipeline_owns_server_and_propagates_failures(monkeypatch, tmp_path, codes, cleanup_fails, expected):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    run = Mock(side_effect=[SimpleNamespace(returncode=code) for code in codes])
    monkeypatch.setattr(pipeline.subprocess, "run", run)
    start = Mock(return_value="owned-id")
    monkeypatch.setattr(pipeline, "start", start)
    cleanup = Mock(side_effect=OSError() if cleanup_fails else None)
    monkeypatch.setattr(pipeline, "docker", cleanup)
    args = SimpleNamespace(assistant_model="assistant", judge_model="judge", port=18089)
    assert pipeline.execute(args) == expected
    if codes[0] == 0:
        cleanup.assert_called_once_with("rm", "-f", "owned-id")
    else:
        start.assert_not_called()
        cleanup.assert_not_called()
    report = json.loads(next(tmp_path.glob("reports/pipeline/*/summary.json")).read_text())
    assert report["status"] == ("PASS" if expected == 0 else "FAIL")


def test_interrupt_cleans_owned_container(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    monkeypatch.setattr(pipeline.subprocess, "run", Mock(side_effect=[
        SimpleNamespace(returncode=0), KeyboardInterrupt()]))
    monkeypatch.setattr(pipeline, "start", Mock(return_value="owned-id"))
    cleanup = Mock()
    monkeypatch.setattr(pipeline, "docker", cleanup)
    assert pipeline.execute(SimpleNamespace(assistant_model="a", judge_model="j", port=18089)) == 130
    cleanup.assert_called_once_with("rm", "-f", "owned-id")


def test_failed_start_does_not_remove_an_existing_container(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    monkeypatch.setattr(pipeline.subprocess, "run", Mock(return_value=SimpleNamespace(returncode=0)))
    monkeypatch.setattr(pipeline, "start", Mock(side_effect=OSError("Port occupied")))
    cleanup = Mock()
    monkeypatch.setattr(pipeline, "docker", cleanup)
    assert pipeline.execute(SimpleNamespace(assistant_model="a", judge_model="j", port=18089)) == 1
    cleanup.assert_not_called()
