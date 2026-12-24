"""Shared test setup."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components/ in tests that use hass."""
    yield


@pytest.fixture(autouse=True)
def no_retry_pause(monkeypatch):
    """Retries wait a few seconds in real use; not in tests."""
    from custom_components.conditions_watcher import openmeteo
    monkeypatch.setattr(openmeteo, "RETRY_DELAY_S", 0)
