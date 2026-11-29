"""Validate live judge verdicts against human labels on saved synthetic answers."""

from pathlib import Path

import pytest

from runner import load_cases


CASES = load_cases(Path(__file__).resolve().parents[1] / "datasets" / "holdings_examples.json")


@pytest.mark.parametrize("judged_case", CASES,
                         ids=lambda case: f"{case.id}--expected-{case.human_label}: {case.assistant_response}",
                         indirect=True)
def test_judge_agrees_with_human(judged_case):
    assert judged_case["agrees_with_human"], (
        f"Human: {judged_case['human_label']}; judge: {judged_case['verdict']}. "
        f"Reason: {judged_case['reason']}"
    )
