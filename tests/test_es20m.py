"""Tests of the whole integration against a simulated ES20M."""

import asyncio
from datetime import timedelta
import time
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.tplink_custom.const import DOMAIN
from custom_components.tplink_custom.coordinator import RETRY_BACKOFF_DELAY
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_HOST,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util

from .simulated_es20m import HOST, SimulatedES20M

PKG = "custom_components.tplink_custom"
LIGHT = "light.dimmer"


@pytest.fixture
async def dimmer(socket_enabled):
    """A dimmer listening on this computer."""
    dimmer = SimulatedES20M()
    await dimmer.start()
    yield dimmer
    await dimmer.stop()


@pytest.fixture(autouse=True)
def _no_retry_delay():
    """Do not wait before the second attempt."""
    with patch(f"{PKG}.coordinator.RETRY_BACKOFF_DELAY", 0):
        yield


@pytest.fixture
def entry(hass, dimmer):
    """The dimmer's config entry, not set up yet."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Dimmer",
        unique_id="aa:bb:cc:dd:ee:ff",
        data={CONF_HOST: HOST, CONF_PORT: dimmer.port},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def coordinator(hass, entry):
    """The coordinator of a dimmer that was set up."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.parent_coordinator


async def _disconnected(dimmer):
    """Wait for the simulator to notice that its connections were closed."""
    async with asyncio.timeout(2):
        while dimmer.open_connections:
            await asyncio.sleep(0)


async def test_setup_and_unload(hass, dimmer, entry, coordinator):
    """Setup never opens two connections at once, and none is left open."""
    assert hass.states.get(LIGHT).state == STATE_OFF
    await _disconnected(dimmer)
    # Setup closes its connection, so the first poll uses a new one.
    assert dimmer.connections == 2
    assert dimmer.max_open == 1

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE


async def test_polls_every_30_seconds(hass, dimmer, coordinator):
    """Each poll uses one connection, closes it, and updates the light."""
    assert coordinator.update_interval == timedelta(seconds=30)
    before = dimmer.connections
    dimmer.sysinfo["relay_state"] = 1

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=32))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(LIGHT).state == STATE_ON
    assert dimmer.connections == before + 1
    await _disconnected(dimmer)


async def test_turn_on_and_off(hass, dimmer, coordinator):
    """The light is switched on the device."""
    for service, relay_state in (("turn_on", 1), ("turn_off", 0)):
        await hass.services.async_call(
            "light", service, {ATTR_ENTITY_ID: LIGHT}, blocking=True
        )
        assert dimmer.sysinfo["relay_state"] == relay_state
    assert dimmer.max_open == 1


async def test_brightness_and_transition(hass, dimmer, coordinator):
    """The light action's brightness and transition reach the device."""
    await hass.services.async_call(
        "light",
        "turn_on",
        {ATTR_ENTITY_ID: LIGHT, "brightness": 51, "transition": 2},
        blocking=True,
    )
    assert dimmer.transitions == [{"brightness": 20, "duration": 2000}]


async def test_unreachable_then_recovers(hass, dimmer, coordinator):
    """A dimmer that refuses connections stays unavailable until it answers."""
    await dimmer.stop()
    # Three failed polls, then the first of two skipped ones.
    for _ in range(4):
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE

    await dimmer.start()
    before = dimmer.connections
    await coordinator.async_refresh()
    assert dimmer.connections == before, "the second skipped poll reached the device"
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE

    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_OFF


async def test_frozen_dimmer(hass, dimmer, coordinator):
    """A dimmer that resets every connection is unavailable, and not flooded."""
    dimmer.mode = "reset"
    before = dimmer.connections
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    # python-kasa tries 4 times, and the coordinator asks it twice.
    assert dimmer.connections - before <= 8
    assert dimmer.max_open == 1


async def test_log_shows_name_and_address(hass, dimmer, coordinator, caplog):
    """Errors name the device as the user does, also while it is unreachable."""
    registry = dr.async_get(hass)
    device = registry.async_get_device_by_identifier(
        (DOMAIN, coordinator.device.device_id), coordinator.config_entry.entry_id
    )
    dimmer.mode = "reset"
    await coordinator.async_refresh()
    assert f"Update failed for {device.name} ({HOST}) (failure #1)" in caplog.text
    assert f"Error fetching {device.name} ({HOST}) data" in caplog.text

    registry.async_update_device(device.id, name_by_user="Pantry")
    await coordinator.async_refresh()
    assert f"Update failed for Pantry ({HOST}) (failure #2)" in caplog.text


async def test_brief_resets_stay_available(hass, dimmer, coordinator):
    """The second attempt hides a short run of resets."""
    dimmer.reset_next = 5  # more than python-kasa retries by itself
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert dimmer.reset_next == 0
    assert hass.states.get(LIGHT).state == STATE_OFF


async def test_resets_for_a_few_seconds_stay_available(hass, dimmer, coordinator):
    """The real pause before the retry outlasts resets of a few seconds."""
    before = dimmer.connections
    dimmer.reset_until = time.monotonic() + 3
    with patch(f"{PKG}.coordinator.RETRY_BACKOFF_DELAY", RETRY_BACKOFF_DELAY):
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(LIGHT).state == STATE_OFF
    # 4 quick tries by python-kasa, then one that works.
    assert dimmer.connections - before == 5
    assert dimmer.max_open == 1


async def test_silent_dimmer(hass, dimmer, coordinator):
    """A dimmer that accepts connections but never answers does not block polling."""
    dimmer.mode = "hang"
    with patch(f"{PKG}.coordinator.UPDATE_TIMEOUT", 0.05):
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    await _disconnected(dimmer)

    dimmer.mode = "ok"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_OFF
    assert dimmer.max_open == 1


async def test_setup_waits_for_unreachable_dimmer(hass, dimmer, entry):
    """Setup is tried again later when the dimmer is unreachable."""
    await dimmer.stop()
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_options_suggest_30_seconds(hass, entry, coordinator):
    """The options form suggests the interval that is safe for an ES20M."""
    form = await hass.config_entries.options.async_init(entry.entry_id)
    defaults = {key.schema: key.default() for key in form["data_schema"].schema}
    assert defaults[CONF_SCAN_INTERVAL] == 30
