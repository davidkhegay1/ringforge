"""Shared test setup.

No test may ever reach the real Claude API, even on a computer where the key is set in
ANTHROPIC_API_KEY or in a .env file: the key lookup only sees what a test puts there, and
creating a real client fails loudly.
"""
import pytest

from ringforge import reference


@pytest.fixture(autouse=True)
def no_real_api(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(reference, "dotenv_paths", lambda: [])

    def refuse(key):
        raise AssertionError("tests must not create a real Anthropic client")
    monkeypatch.setattr(reference, "make_client", refuse)
