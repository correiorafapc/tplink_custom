"""Shared fixtures."""

import pytest
from pytest_homeassistant_custom_component.common import mock_component


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load integrations from custom_components."""


@pytest.fixture
def mock_bluetooth_adapters():
    """Skip the plugin's Bluetooth setup, which this integration does not use.

    It fails with newer habluetooth releases than the plugin was built for.
    """


@pytest.fixture(autouse=True)
def _camera_dependencies(hass):
    """Treat the video integrations as loaded, so their packages are not needed."""
    for domain in ("ffmpeg", "stream"):
        mock_component(hass, domain)
