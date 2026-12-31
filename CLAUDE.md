# tplink_custom

Custom Home Assistant integration for TP-Link Kasa/Tapo devices: a fork of the core
`tplink` integration, hardened for slow and unstable devices, mainly the ES20M dimmer
and SMART/KLAP plugs such as the S505. The code is in `custom_components/tplink_custom/`.

## Rules

- Stability of the ES20M comes first. Never add requests, open connections in parallel
  or poll faster without saying so clearly and asking first.
- Do not remove or simplify code marked `FIX n`. Each one solves a real failure. Read its
  comment first.
- Keep the domain `tplink_custom`, so it can coexist with core `tplink`.
- Do not change unique IDs, device identifiers or the config entry format without a
  migration. That would break existing entities and automations.
- Never commit IP addresses, MAC addresses, credentials, tokens or logs that contain
  them. This repository is public.
- Keep the Apache 2.0 `LICENSE` and `NOTICE`.

## How polling works (`coordinator.py`)

1. If the device failed 3 or more times in a row, some polls are skipped (backoff).
2. Only one poll runs at a time (`_update_lock`).
3. The update has a 25 s limit (`UPDATE_TIMEOUT`) and is retried once after 5 s
   (`RETRY_BACKOFF_DELAY`). python-kasa also makes 4 quick tries within each attempt.
   Authentication errors are not retried.
4. The connection is closed after every poll, successful or not.

`_async_update_data` returning normally means "success" to Home Assistant. A poll that did
not reach the device must raise `UpdateFailed`, or a dead device shows as available.

## Polling interval

In this order: the value saved in the options, `DEVICE_SCAN_INTERVALS` in `__init__.py`
(ES20M: 30 s), then `DEFAULT_SCAN_INTERVAL` in `const.py` (5 s).

## Known device behaviour

- **ES20M:** limited TCP stack. It can freeze and reset every connection
  (`[Errno 104] Connection reset by peer` on port 9999) until its Restart button is
  pressed. This is also reported with TP-Link's own firmware updates installed, so do not
  assume a code change caused it. Compare the traffic before and after.
- **KS200M:** can reset connections briefly and then recover without help, also at a
  30 s interval. The 5 s pause before the retry is meant to hide this.
- **S505 and other SMART/KLAP devices:** can time out on large grouped requests, often
  overnight. `SMART_BATCH_SIZE = 2` keeps requests small; 1 turns grouping off.

## Updating python-kasa

- The version is pinned in `manifest.json`. Use the version Home Assistant core uses:
  `homeassistant/components/tplink/manifest.json` in home-assistant/core.
- Read the python-kasa changelog, and check every `from kasa` import still exists.
- Compare what the old and new versions send to an ES20M (`kasa/iot/`, `protocols/`,
  `transports/`).
- 0.13.0 is the minimum: `entity.py` uses `Device.is_available`.
- Also update the version in `requirements_test.txt`, `README.md` and at the end of
  `CHANGELOG.md`.

## Testing

Run the tests with `pip install -r requirements_test.txt` and `pytest` (Python 3.14).
GitHub runs them on every pull request (`.github/workflows/tests.yml`). They cover adding a
device, signing in again, the polling rules, and the whole integration against a simulated
ES20M (`tests/simulated_es20m.py`) that can refuse, reset or ignore connections.

They use the Home Assistant version that `pytest-homeassistant-custom-component` was made
for, which can be older than the current one, and no SMART/KLAP device. Before a release,
also load the integration in the current Home Assistant with simulated devices.
python-kasa's repository has recorded responses in `tests/fixtures/` for ES20M, S505, HS300,
P300 and H100. Check:

- setup, refresh, on/off and unload
- a device that refuses connections stays unavailable, then recovers
- the options form suggests 30 s for an ES20M

Simulated devices do not reproduce freezes. Say so, and ask for a test on real devices.

## Text

`strings.json` and `translations/en.json` must both be updated. Home Assistant only reads
`translations/en.json` for custom integrations, and it cannot use `[%key:...%]` references.

## Releasing

1. Work on a branch and open a pull request. Do not push to `main`.
2. Raise `version` in `manifest.json` and add an entry to `CHANGELOG.md`.
3. Merge the pull request **first**.
4. Create the release from `main` with a tag that matches the manifest (`v0.6.2` for
   `0.6.2`). A release made before the merge contains the old code.

Users install it through the Home Assistant Marketplace (built-in HACS since 2026.11).
The minimum Home Assistant version is in `hacs.json`.
