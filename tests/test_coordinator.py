"""Tests of the polling rules: retry, backoff, time limit and disconnecting."""

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from kasa import AuthenticationError, KasaException
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tplink_custom.const import DOMAIN
from custom_components.tplink_custom.coordinator import TPLinkDataUpdateCoordinator
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr

PKG = "custom_components.tplink_custom"
DOWN = KasaException("down")


@pytest.fixture
def device():
    """A device that answers."""
    device = MagicMock(host="192.0.2.1", children=[])  # documentation-only address
    device.update = AsyncMock()
    device.protocol.close = AsyncMock()
    return device


@pytest.fixture
def coordinator(hass, device):
    """A coordinator that does not wait before the second attempt."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    with patch(f"{PKG}.coordinator.RETRY_BACKOFF_DELAY", 0):
        yield TPLinkDataUpdateCoordinator(hass, device, timedelta(seconds=30), entry)


async def test_disconnects_after_success(coordinator, device):
    """The connection is closed after a poll that worked."""
    await coordinator.async_refresh()

    assert coordinator.last_update_success
    device.update.assert_awaited_once()
    device.protocol.close.assert_awaited_once()


async def test_one_retry_hides_a_brief_error(coordinator, device):
    """One failed attempt is retried on a new connection."""
    device.update.side_effect = [DOWN, None]
    await coordinator.async_refresh()

    assert coordinator.last_update_success
    assert device.update.await_count == 2
    assert device.protocol.close.await_count == 2


async def test_fails_after_two_attempts(coordinator, device):
    """There is no third attempt, and the connection is closed."""
    device.update.side_effect = DOWN
    await coordinator.async_refresh()

    assert not coordinator.last_update_success
    assert device.update.await_count == 2
    assert device.protocol.close.await_count == 2


async def test_wrong_password_is_not_retried(coordinator, device):
    """Wrong credentials ask the user to sign in again, after one attempt."""
    device.update.side_effect = AuthenticationError("bad")
    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()

    device.update.assert_awaited_once()


async def test_time_limit(coordinator, device):
    """An update that never ends fails instead of blocking later polls."""

    async def _never(**kwargs):
        await asyncio.Event().wait()

    device.update.side_effect = _never
    with patch(f"{PKG}.coordinator.UPDATE_TIMEOUT", 0.01):
        await coordinator.async_refresh()
    assert not coordinator.last_update_success

    device.update.side_effect = None
    await coordinator.async_refresh()
    assert coordinator.last_update_success


async def test_backoff(coordinator, device):
    """From the third failure on, 2, 4 and then 8 polls are skipped each time."""
    device.update.side_effect = DOWN
    polled = []
    for _ in range(30):
        device.update.reset_mock()
        await coordinator.async_refresh()
        polled.append(device.update.await_count > 0)
        # A skipped poll must not show the device as available.
        assert not coordinator.last_update_success

    skipped = "".join("P" if reached else "-" for reached in polled)
    assert skipped == "PPP--P----P--------P--------P-"


async def test_success_resets_the_backoff(coordinator, device):
    """After a poll that worked, it takes three failures to skip polls again."""
    device.update.side_effect = [DOWN, DOWN] * 2 + [None] + [DOWN, DOWN] * 3
    for expected in (False, False, True, False, False, False):
        await coordinator.async_refresh()
        assert coordinator.last_update_success is expected

    assert device.update.await_count == 11
    await coordinator.async_refresh()
    assert device.update.await_count == 11


async def test_one_poll_at_a_time(coordinator, device):
    """A poll that starts during another one does not reach the device."""
    release = asyncio.Event()
    started = asyncio.Event()

    async def _slow(**kwargs):
        started.set()
        await release.wait()

    device.update.side_effect = _slow
    first = asyncio.create_task(coordinator._async_update_data())
    await started.wait()
    async with asyncio.timeout(1):
        await coordinator._async_update_data()
    device.update.assert_awaited_once()

    release.set()
    await first


async def test_missing_child_is_removed(hass, device, caplog):
    """A child the device no longer reports leaves Home Assistant, others stay."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    other_entry = MockConfigEntry(domain=DOMAIN)
    other_entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    for owner, device_id in (
        (entry, "kept"),
        (entry, "gone"),
        (other_entry, "gone"),
    ):
        registry.async_get_or_create(
            config_entry_id=owner.entry_id, identifiers={(DOMAIN, device_id)}
        )

    kept, gone = MagicMock(device_id="kept"), MagicMock(device_id="gone")
    device.children = [kept, gone]
    coordinator = TPLinkDataUpdateCoordinator(
        hass, device, timedelta(seconds=30), entry
    )
    device.children = [kept]
    await coordinator.async_refresh()

    assert coordinator.last_update_success
    assert coordinator.removed_child_device_ids == {"gone"}

    def _registered(device_id, owner):
        return registry.async_get_device_by_identifier(
            (DOMAIN, device_id), owner.entry_id
        )

    assert _registered("kept", entry)
    assert not _registered("gone", entry)
    assert _registered("gone", other_entry)
    # Home Assistant's warning about functions it is going to remove.
    assert "will stop working" not in caplog.text
