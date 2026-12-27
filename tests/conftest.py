"""Opt-in isolation for tests that create repositories, indexes or commits."""
from __future__ import annotations

import os

import pytest


@pytest.fixture
def isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    # cwd alone cannot override repository pointers inherited from a parent hook.
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_TEMPLATE_DIR", "")
