"""Quota accounting uses a fake clock; tests never sleep or contact a provider."""

import io
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from university_api.groq_client import GroqClient, GroqError
from university_api.request_budget import RequestBudget, retry_seconds


def test_budget_waits_and_expires():
    now = [0]
    budget = RequestBudget(clock=lambda: now[0])
    budget.reserve(6000)
    with pytest.raises(ValueError, match="60 seconds"):
        budget.reserve(6000)
    now[0] = 60
    budget.reserve(6000)


def test_oversize_not_reserved():
    budget = RequestBudget()
    with pytest.raises(ValueError, match="exceeds"):
        budget.reserve(7401)
    assert not budget.entries


@pytest.mark.parametrize('value', ['secret', 'nan', '-1', None])
def test_untrusted_retry_header(value):
    assert retry_seconds(value) is None


def test_retry_header_cooldown_prevents_next_network_call(monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'gsk_testfixture')
    client = GroqClient()
    client.opener = Mock()
    client.opener.open.side_effect = HTTPError('hidden', 429, 'secret',
                                               {'retry-after': '120'}, io.BytesIO(b'secret'))
    with pytest.raises(GroqError, match='120 seconds'):
        client.complete([{'role': 'user', 'content': 'test'}])
    with pytest.raises(GroqError, match='no request sent'):
        client.complete([{'role': 'user', 'content': 'test'}])
    assert client.opener.open.call_count == 1
