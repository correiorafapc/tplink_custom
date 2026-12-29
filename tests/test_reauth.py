"""Tests for signing in again after the TP-Link password changed."""

from unittest.mock import AsyncMock, MagicMock, patch

from kasa import AuthenticationError, KasaException
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tplink_custom import get_credentials
from custom_components.tplink_custom.const import CONF_CREDENTIALS_HASH, DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResultType

PKG = "custom_components.tplink_custom"
HOST = "192.0.2.1"  # documentation-only address
MAC = "aa:bb:cc:dd:ee:ff"
OTHER_MAC = "aa:bb:cc:dd:ee:00"
LOGIN = {CONF_USERNAME: "user@example.com", CONF_PASSWORD: "new-password"}


@pytest.fixture
def device():
    """A device that accepts the new password."""
    device = MagicMock(host=HOST, mac=MAC, credentials_hash="new-hash", children=[])
    device.update = AsyncMock()
    device.config.uses_http = False
    return device


@pytest.fixture
def setup_entry(device):
    """Replace device access and the entry setup."""
    with (
        patch(
            f"{PKG}.config_flow.Discover.discover_single",
            AsyncMock(return_value=device),
        ),
        patch(f"{PKG}.async_setup_entry", return_value=True) as setup,
        patch(f"{PKG}.async_unload_entry", return_value=True),
    ):
        yield setup


@pytest.fixture
def entry(hass):
    """An existing entry whose saved password no longer works."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=MAC,
        data={CONF_HOST: HOST, CONF_CREDENTIALS_HASH: "old-hash"},
    )
    entry.add_to_hass(hass)
    return entry


async def _submit(hass, entry):
    form = await entry.start_reauth_flow(hass)
    assert form["type"] is FlowResultType.FORM
    assert form["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(form["flow_id"], LOGIN)
    await hass.async_block_till_done()
    return result


async def test_new_password_is_saved(hass, entry, setup_entry):
    """The new password is stored and the device is set up again."""
    result = await _submit(hass, entry)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data == {CONF_HOST: HOST, CONF_CREDENTIALS_HASH: "new-hash"}
    credentials = await get_credentials(hass)
    assert credentials.username == LOGIN[CONF_USERNAME]
    assert credentials.password == LOGIN[CONF_PASSWORD]
    setup_entry.assert_called_once()


async def test_other_device_at_same_address(hass, entry, device, setup_entry):
    """Another device now using the address does not change this entry."""
    device.mac = OTHER_MAC
    result = await _submit(hass, entry)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert entry.data[CONF_CREDENTIALS_HASH] == "old-hash"
    assert await get_credentials(hass) is None
    setup_entry.assert_not_called()


@pytest.mark.parametrize(
    ("error", "errors"),
    [
        (AuthenticationError("bad"), {CONF_PASSWORD: "invalid_auth"}),
        (KasaException("down"), {"base": "cannot_connect"}),
    ],
)
async def test_can_try_again_after_error(
    hass, entry, device, setup_entry, error, errors
):
    """A wrong password or a busy device keeps the form open."""
    device.update.side_effect = error
    form = await _submit(hass, entry)
    assert form["type"] is FlowResultType.FORM
    assert form["errors"] == errors
    assert await get_credentials(hass) is None

    device.update.side_effect = None
    result = await hass.config_entries.flow.async_configure(form["flow_id"], LOGIN)
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"


async def test_adding_a_configured_device_still_aborts(hass, entry, setup_entry):
    """The duplicate check still applies when adding a device."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={CONF_HOST: HOST}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
