"""Shared live-eval options; default unit tests do not request these fixtures."""

import os

import pytest
from openai import OpenAI

from wealthfolio_client import WealthfolioError, read_local_key


def pytest_addoption(parser):
    parser.addoption("--judge-model", default=os.getenv("OPENAI_MODEL"))
    parser.addoption("--assistant-model", default=None)
    parser.addoption("--wealthfolio-url", default=None)
    parser.addoption("--wealthfolio-container", default=None)
    parser.addoption("--seed-holdings", action="store_true", default=False)


@pytest.fixture(scope="session")
def judge_model(pytestconfig):
    model = pytestconfig.getoption("--judge-model")
    if not model:
        pytest.fail("Set OPENAI_MODEL or pass --judge-model", pytrace=False)
    return model


@pytest.fixture(scope="session")
def judge_client(pytestconfig, judge_model):
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        base_url = pytestconfig.getoption("--wealthfolio-url")
        if not base_url:
            pytest.fail("Set OPENAI_API_KEY or pass --wealthfolio-url", pytrace=False)
        try:
            key = read_local_key(base_url)
        except WealthfolioError as exc:
            pytest.fail(str(exc), pytrace=False)
    with OpenAI(api_key=key, timeout=30.0, max_retries=0) as client:
        yield client
