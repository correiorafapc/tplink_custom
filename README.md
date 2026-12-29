# TP-Link Smart Home (Custom)

A customized fork of the Home Assistant core **TP-Link** integration, hardened
for **stability with slower and flaky TP-Link devices** — in particular the IOT
**ES20M** dimmer and the SMART/KLAP-protocol devices (P1xx, KS2xx, L5xx and
Matter-capable models).

The core integration assumes devices respond quickly and hold a persistent
connection. Some TP-Link hardware doesn't, which shows up as repeated
`Unable to query the device ... TimeoutError`, entities flipping to
*unavailable*, and (on the ES20M) the device freezing. This fork addresses
that mainly in the update coordinator, with supporting changes to setup,
credentials and the config flow.

## Attribution

This integration is **based on the Home Assistant core TP-Link integration**,
licensed under the **Apache License 2.0**. This is a modified redistribution;
all original copyright and license notices are retained. See `LICENSE` and
`NOTICE`.

Original source: https://github.com/home-assistant/core/tree/dev/homeassistant/components/tplink

## What's different from core

See `CHANGELOG.md` for version history. In short:

### Polling (`coordinator.py`)

- **Overlapping-poll guard** — skips a new poll if the previous one is still
  running, instead of stacking requests on the device.
- **Fresh connection each cycle** — closes the protocol connection after every
  poll and after errors, avoiding stale-connection hangs on devices with a
  limited TCP stack.
- **Hard update timeout** (`UPDATE_TIMEOUT`, 25 s) — a hung connection can never
  hold the coordinator lock open indefinitely.
- **Retry-once on transient errors** — one quick in-cycle retry before marking a
  device unavailable, since many resets are transient.
- **Consecutive-failure backoff** — progressively skips cycles for a repeatedly
  failing device so it isn't hammered, and self-recovers on the first clean poll.
- **Clearer failure logging** — logs the real exception type/message.
- **Quieter logs** — demotes python-kasa's noisy per-module
  "... after first update" ERROR lines to DEBUG (genuine failures still logged).
  python-kasa 0.13.0 already does this itself; the filter remains as a safeguard.

### Setup and connection (`__init__.py`, `const.py`)

- **Smaller requests for SMART/KLAP devices** (`SMART_BATCH_SIZE`, 2) — avoids
  timeouts on devices such as the S505 when they are briefly busy.
- **Configurable polling interval** — set per device in the integration's
  options. Without a saved value, the ES20M polls every 30 s and everything
  else every 5 s.
- **Setup timeout** — a hung device can't block setup indefinitely, and the setup
  connection is closed before polling starts.
- **Credentials survive restarts** — shared TP-Link credentials are saved to
  Home Assistant's `.storage` folder instead of being kept only in memory.

### Config flow (`config_flow.py`)

- **IP changes are picked up** — a configured device that gets a new DHCP address
  has its host updated automatically.
- **Re-authentication** — prompts for new credentials when the stored ones stop
  working.

### Entities (`entity.py`)

- **Offline hub devices** — entities of a child device show as *unavailable* when
  the hub reports that device as offline.

Packaging: the domain is **`tplink_custom`** (so it can coexist with the core
`tplink` integration) and the manifest carries a `version`.

## Requirements

- Home Assistant **2026.8** or newer. Tested with 2026.12.4.
- `python-kasa[speedups]==0.13.0` (declared in the manifest; HA installs it
  automatically).

## Installation (via HACS)

1. HACS → **Integrations** → three-dot menu → **Custom repositories**.
2. Add this repository's URL, category **Integration**.
3. Install **"TP-Link Smart Home (Custom)"**, then **restart Home Assistant**.
4. Add it via **Settings → Devices & Services → Add Integration** and enter the
   device's IP address or hostname. Devices found through DHCP are also offered,
   and are only added after you confirm.

> If you also run the built-in TP-Link integration, note both may try to
> discover the same devices. Using the custom domain avoids a hard collision,
> but you may prefer to run only one for a given device.

## Tuning

The stability constants live at the top of `coordinator.py`
(`UPDATE_TIMEOUT`, `BACKOFF_THRESHOLD`, `BACKOFF_SKIP_COUNT`,
`MAX_BACKOFF_SKIPS`, `RETRY_BACKOFF_DELAY`). Adjust to taste for your devices
and poll interval.

`SMART_BATCH_SIZE` is in `const.py`. Set it to 1 to turn batching off if SMART
devices still time out.

> **ES20M:** the options form suggests 5 seconds when no interval has been saved.
> Enter 30 before saving, or the dimmer will be polled every 5 seconds.

## Maintenance notes

- This is a fork of core copied at a point in time; parts of the tree
  (e.g. `config_flow.py`) may lag current core. When syncing with upstream,
  re-apply the changes listed under *What's different from core*.
- Consider contributing the transient-retry / connection-close behaviour
  upstream if it proves broadly useful.

## License

Apache License 2.0 — see [LICENSE](LICENSE).
Modifications © 2026 correiorafapc. Based on Home Assistant core
(© Home Assistant contributors).
