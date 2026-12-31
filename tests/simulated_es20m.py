"""A simulated ES20M dimmer that answers python-kasa over real local connections."""

import asyncio
import json
import struct
import time

from kasa.transports.xortransport import XorEncryption

HOST = "127.0.0.1"

SYSINFO = {
    "alias": "Dimmer",
    "brightness": 50,
    "dev_name": "Wi-Fi Smart Dimmer with sensor",
    "deviceId": "SIMULATED-ES20M",
    "err_code": 0,
    "feature": "TIM",
    "hw_ver": "1.0",
    "led_off": 0,
    "mac": "AA:BB:CC:DD:EE:FF",
    "mic_type": "IOT.SMARTPLUGSWITCH",
    "model": "ES20M(US)",
    "on_time": 0,
    "relay_state": 0,
    "rssi": -50,
    "sw_ver": "1.0.11",
    "updating": 0,
}


ANSWERS = {
    ("time", "get_time"): {
        "err_code": 0,
        "year": 2026,
        "month": 1,
        "mday": 1,
        "hour": 12,
        "min": 0,
        "sec": 0,
    },
    ("time", "get_timezone"): {"err_code": 0, "index": 39},
}


class SimulatedES20M:
    """Counts connections and can reset them, hang or refuse them."""

    def __init__(self) -> None:
        self.sysinfo = dict(SYSINFO)
        self.port: int | None = None
        self.mode = "ok"  # or "reset", "hang"
        self.reset_next = 0  # reset this many connections, then answer again
        self.reset_until = 0.0  # reset connections until this time.monotonic()
        self.connections = 0
        self.max_open = 0
        self.transitions: list[dict] = []  # set_dimmer_transition calls received
        self._open: set[asyncio.StreamWriter] = set()
        self._server: asyncio.Server | None = None

    @property
    def open_connections(self) -> int:
        """Connections that are open now."""
        return len(self._open)

    async def start(self) -> None:
        """Listen, on the same port as before after a stop."""
        self._server = await asyncio.start_server(self._serve, HOST, self.port or 0)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        """Refuse new connections."""
        self._server.close()
        for writer in list(self._open):
            writer.close()
        await self._server.wait_closed()

    async def _serve(self, reader, writer) -> None:
        self.connections += 1
        self._open.add(writer)
        self.max_open = max(self.max_open, len(self._open))
        try:
            while True:
                size = struct.unpack(">I", await reader.readexactly(4))[0]
                request = json.loads(
                    XorEncryption.decrypt(await reader.readexactly(size))
                )
                if (
                    self.mode == "reset"
                    or self.reset_next
                    or time.monotonic() < self.reset_until
                ):
                    self.reset_next = max(0, self.reset_next - 1)
                    writer.transport.abort()
                    return
                if self.mode == "hang":
                    await reader.read()  # until the other side gives up
                    return
                writer.write(XorEncryption.encrypt(json.dumps(self._answer(request))))
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self._open.discard(writer)
            writer.close()

    def _answer(self, request: dict) -> dict:
        return {
            module: {name: self._call(module, name, args) for name, args in calls.items()}
            for module, calls in request.items()
        }

    def _call(self, module: str, name: str, args: dict | None) -> dict:
        if (module, name) == ("system", "get_sysinfo"):
            return self.sysinfo
        if (module, name) == ("system", "set_relay_state"):
            self.sysinfo["relay_state"] = args["state"]
            return {"err_code": 0}
        if (module, name) == ("smartlife.iot.dimmer", "set_dimmer_transition"):
            self.transitions.append(args)
            self.sysinfo["relay_state"] = int(args["brightness"] > 0)
            return {"err_code": 0}
        return ANSWERS.get(
            (module, name), {"err_code": -1, "err_msg": "module not support"}
        )
