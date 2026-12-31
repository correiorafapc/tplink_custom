# Changelog

All notable changes to this custom integration, relative to the upstream
Home Assistant core **TP-Link** integration it is based on.

The format is loosely based on [Keep a Changelog](https://keepachangelog.com/).
This project is a modified redistribution of HA core (Apache License 2.0).

---

## [0.6.8]

### Changed
- **Longer pause before the retry** (`coordinator.py`, FIX 7). When a poll fails,
  the integration now waits 5 seconds instead of 1 before its second attempt, so a
  device that resets connections for a few seconds no longer turns unavailable. This
  is meant for the short failures seen on KS200M switches. The number of requests
  stays the same. A device that is really down shows as unavailable about 4 seconds
  later than before.

---

## [0.6.7]

### Changed
- **Ready for Home Assistant 2028.2** (`light.py`, `siren.py`, `climate.py`).
  Constants that Home Assistant removes in that version are no longer used, so
  Home Assistant 2027.1 stops logging "The deprecated constant ... was used from
  tplink_custom". Nothing changes in how devices are controlled.

---

## [0.6.6]

### Changed
- **Ready for Home Assistant 2027.8** (`coordinator.py`). Two device registry calls
  that stop working in that version were replaced. They ran only when a device
  stopped reporting one of its child devices, such as an outlet of a power strip.

---

## [0.6.5]

### Changed
- **Device names in the log** (`coordinator.py`). Warnings and errors about a
  device now show its name in Home Assistant next to its IP address, such as
  `Update failed for Pantry light (192.0.2.1)`, also while it is unreachable.

---

## [0.6.4]

### Fixed
- **Connection left open after adding a device** (`config_flow.py`). The form that
  adds a device, or signs in again, kept its connection open while the device was
  being set up on a second one. The ES20M can reset when two are open at once. The
  form now closes its connection first, including when it ends with an error.

---

## [0.6.3]

### Fixed
- **New TP-Link password could not be saved** (`config_flow.py`). After asking for
  new credentials, the form stopped with "already configured" and discarded them,
  so the device stayed signed out. They are now saved and the device reconnects.
  If a different device answers at the saved address, nothing is changed.

### Added
- First automated tests, covering re-authentication (`tests/`).

---

## [0.6.2]

### Fixed
- **Unreachable devices shown as available** (`coordinator.py`). Polls skipped by
  the failure backoff counted as successful, so a device that had stopped
  answering went back to its last known state between attempts, and the same error
  was logged again on each one. It now stays unavailable until it answers.

---

## [0.6.1]

### Changed
- Updated `python-kasa` from 0.12.0 to **0.13.0**, the version Home Assistant
  core 2026.12.4 uses. Most relevant here: KLAP updates for IOT devices are
  split into smaller requests, and KLAP responses are validated.
- **Offline hub children** (`entity.py`). Entities of a child device the hub
  reports as offline now show as unavailable, using python-kasa's new
  `is_available`. The matching `available` feature is excluded, so it does not
  get an entity of its own.
- The minimum Home Assistant version in `hacs.json` is now **2026.8.0**, the
  first release with the device registry lookup used by `entity.py`.
- Updated the README to cover changes outside `coordinator.py`, and to install
  through the Home Assistant Marketplace, which replaced HACS in 2026.11.

### Fixed
- **Child devices were not linked to their parent** (`entity.py`). The device
  registry lookup was called with the wrong arguments and never found the
  parent, so strip outlets and hub sensors had no "connected via" device.
- The parent device is now registered before the platforms load
  (`__init__.py`), so the link also works on first setup.
- **ES20M options suggested the wrong interval** (`config_flow.py`). The form
  offered 5 seconds instead of the model's safe 30, so saving it made the dimmer
  poll six times as often. Intervals that are already saved are not changed.

---

## [0.6.0]

### Changed
- Updated `python-kasa` from 0.10.2 to **0.12.0**. When a batched request to a
  SMART device times out, the library now turns batching off for that device
  and retries. IOT devices are no longer queried for HomeKit on every poll.
- **Home Assistant 2026.12 compatibility** (`entity.py`). Uses the new
  `Undefined` sentinel, falling back to `UNDEFINED` on older versions, and
  builds `DeviceInfo` once instead of assigning items to it, which is
  deprecated.

### Fixed
- **Discovery never returned any devices** (`__init__.py`). It passed an
  argument `Discover.discover()` does not accept, and the error was swallowed.
  It now broadcasts on every enabled network adapter, and a failure on one
  adapter no longer stops the others.

### Removed
- The vacuum `BATTERY` supported-feature flag (`vacuum.py`).

---

## [0.5.0]

Customized fork focused on **stability for slower / flaky TP-Link devices**
(notably the IOT **ES20M** dimmer and the SMART/KLAP-protocol P1xx, KS2xx,
L5xx and Matter-capable devices). All changes are in the update coordinator
(`coordinator.py`) unless noted.

### Packaging
- Renamed integration domain `tplink` → **`tplink_custom`** so it can be
  installed alongside (without colliding with) the built-in core integration.
- Set integration `name` to **"TP-Link Smart Home (Custom)"** and added a
  `version` field (required for custom integrations).

### Added — polling stability fixes

- **FIX 1 — Overlapping-poll guard.**
  Added an `asyncio.Lock` around the update cycle. If a previous poll is still
  running when the next interval fires, the new poll is skipped instead of
  stacking concurrent requests on the device — a primary cause of the ES20M
  freezing.

- **FIX 2 — Close connection after every poll / on error.**
  The device protocol connection is now explicitly closed after each
  successful poll and after any Kasa error. The ES20M's limited TCP stack
  cannot reliably hold a persistent idle connection between cycles; forcing a
  clean reconnect prevents stale-connection hangs and device freezes.

- **FIX 3 — Hard timeout on `device.update()`.**
  The update call is wrapped in `asyncio.wait_for(..., timeout=UPDATE_TIMEOUT)`
  so a hung connection can never hold the update lock open indefinitely.

- **FIX 4 — Consecutive-failure backoff.**
  After `BACKOFF_THRESHOLD` (3) consecutive failures the coordinator skips
  extra poll cycles, doubling the skip count with each further failure up to
  `MAX_BACKOFF_SKIPS` (8, ~4 min at a 30 s interval). This gives a struggling
  device breathing room instead of hammering it. The failure counter resets on
  the first clean poll (logged at INFO).

- **FIX 6 — Clearer failure logging.**
  On failure the coordinator now logs the actual exception type and message
  (e.g. `TimeoutError: ...`) instead of only the generic translated
  `device_error`, so the root cause is visible.

- **FIX 7 — Retry once before failing.**
  Many ES20M connection resets are transient — the device drops one connection
  but answers cleanly on an immediate second attempt. The update now performs
  one quick retry (after closing the stale connection and pausing
  `RETRY_BACKOFF_DELAY` = 1.0 s) within the same poll cycle before flipping the
  entity to unavailable. Authentication errors are **not** retried.

### Changed — logging noise reduction

- **Demote python-kasa per-module query errors.**
  Added a logging filter (`_ModuleQueryErrorFilter`) on
  `kasa.smart.smartdevice` that demotes the library's own per-module
  "... after first update" ERROR lines to DEBUG. These are emitted inside
  `device.update()` for each module (Time, AutoOff, DeviceModule, Matter…)
  that times out, never propagate as exceptions when the overall update still
  succeeds, and otherwise just spam the log. Genuine failures remain visible
  via the coordinator's own WARNING/UpdateFailed messages.

### Tuning constants (top of `coordinator.py`)

| Constant              | Value | Purpose                                              |
|-----------------------|-------|------------------------------------------------------|
| `UPDATE_TIMEOUT`      | 25 s  | Max wait for one `device.update()` (raised from 15 s; SMART/KLAP devices query several modules over an encrypted handshake and are slower than the IOT ES20M) |
| `BACKOFF_THRESHOLD`   | 3     | Consecutive failures before backing off              |
| `BACKOFF_SKIP_COUNT`  | 2     | Base skip cycles at threshold (doubles each extra)   |
| `MAX_BACKOFF_SKIPS`   | 8     | Hard cap on skipped cycles                           |
| `RETRY_BACKOFF_DELAY` | 1.0 s | Pause before the single in-cycle retry               |

### Note on other files
Files other than `coordinator.py` (`config_flow.py`, `__init__.py`, etc.) may
differ from current core simply because this fork was copied from an earlier
core version. The intentional behavioural changes above are confined to the
update coordinator.

---

## Upstream

Based on the Home Assistant core TP-Link integration:
https://github.com/home-assistant/core/tree/dev/homeassistant/components/tplink

Requires `python-kasa[speedups]==0.13.0`.
