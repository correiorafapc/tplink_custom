"""Tests that the config flow closes its connection before the device is set up."""

from unittest.mock import AsyncMock, MagicMock, patch

from kasa import AuthenticationError, KasaException
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tplink_custom.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResultType

PKG = "custom_components.tplink_custom"
HOST = "192.0.2.1"  # documentation-only address
MAC = "aa:bb:cc:dd:ee:ff"
LOGIN = {CONF_USERNAME: "user@example.com", CONF_PASSWORD: "password"}


@pytest.fixture
def events():
    """Order in which the connection was used, closed and the entry set up."""
    return []


@pytest.fixture
def device(events):
    """A device that records when it is queried and disconnected."""
    device = MagicMock(host=HOST, mac=MAC, alias="Dimmer", credentials_hash=None)
    device.update = AsyncMock(side_effect=lambda: events.append("update"))
    device.protocol.close = AsyncMock(side_effect=lambda: events.append("close"))
    device.config.uses_http = False
    device.config.aes_keys = None
    device.config.port_override = None
    device.config.connection_type.to_dict.return_value = {}
    return device


@pytest.fixture(autouse=True)
def setup_entry(device, events):
    """Replace device access and the entry setup."""

    async def _setup(hass, entry):
        events.append("setup")
        return True

    with (
        patch(
            f"{PKG}.config_flow.Discover.discover_single",
            AsyncMock(return_value=device),
        ),
        patch(f"{PKG}.async_setup_entry", _setup),
        patch(f"{PKG}.async_unload_entry", return_value=True),
    ):
        yield


async def _add(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={CONF_HOST: HOST}
    )
    await hass.async_block_till_done()
    return result


async def test_closed_before_setup_when_adding(hass, events):
    """Adding a device closes the form's connection before setup opens another."""
    result = await _add(hass)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert events == ["update", "close", "setup"]


async def test_closed_before_setup_when_signing_in_again(hass, events):
    """Signing in again closes the form's connection before the reload."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={CONF_HOST: HOST})
    entry.add_to_hass(hass)
    form = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], LOGIN)
    await hass.async_block_till_done()

    assert result["reason"] == "reauth_successful"
    assert events == ["update", "close", "setup"]


async def test_closed_when_already_configured(hass, events):
    """A duplicate device is disconnected too."""
    MockConfigEntry(
        domain=DOMAIN, unique_id=MAC, data={CONF_HOST: HOST}
    ).add_to_hass(hass)
    result = await _add(hass)

    assert result["reason"] == "already_configured"
    assert events == ["update", "close"]


@pytest.mark.parametrize("error", [AuthenticationError("bad"), KasaException("down")])
async def test_closed_after_error(hass, device, events, error):
    """A failed attempt does not leave its connection open."""
    device.update.side_effect = error
    result = await _add(hass)

    assert result["type"] is FlowResultType.FORM
    assert events == ["close"]


async def test_error_while_closing_is_ignored(hass, device):
    """A device that fails to disconnect can still be added."""
    device.protocol.close.side_effect = OSError("reset")
    result = await _add(hass)

    assert result["type"] is FlowResultType.CREATE_ENTRY
