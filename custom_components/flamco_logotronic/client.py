"""BLE client for the Flamco LogoTronic controller (read-only).

The controller requires an encrypted link (passkey pairing) before it sends
notifications, and it does not keep the bond: every connection pairs again.
BlueZ asks a registered agent for the passkey, so this client registers a small
org.bluez.Agent1 on the system D-Bus that answers with the configured passkey.
That only works with a local BlueZ adapter, not with an ESPHome Bluetooth proxy.

No "from __future__ import annotations" here: dbus-fast reads the D-Bus
signatures ("o", "u", ...) from the method annotations at runtime.
"""

import asyncio
from collections.abc import Callable, Iterable
import contextlib
import logging
import time

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from dbus_fast import BusType
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, method

from .const import (
    CONNECT_TIMEOUT,
    NOTIFY_CHAR_UUID,
    PAIR_TIMEOUT,
    READ_PAUSE,
    REPLY_TIMEOUT,
    RETRY_WAITS,
    WRITE_CHAR_UUID,
    WRITE_TIMEOUT,
)
from .protocol import ADDR_COMMISSIONING_DONE, FrameBuffer, Reply, build_read_frame

_LOGGER = logging.getLogger(__name__)

AGENT_PATH = "/flamco_logotronic/agent"


class LogoTronicError(Exception):
    """Communication with the controller failed."""


class PasskeyAgent(ServiceInterface):
    """Minimal BlueZ agent that answers passkey requests."""

    def __init__(self, passkey: int) -> None:
        super().__init__("org.bluez.Agent1")
        self._passkey = passkey

    @method()
    def Release(self):  # noqa: N802
        pass

    @method()
    def RequestPasskey(self, device: "o") -> "u":  # noqa: N802, F821, UP037
        return self._passkey

    @method()
    def RequestPinCode(self, device: "o") -> "s":  # noqa: N802, F821, UP037
        return f"{self._passkey:06d}"

    @method()
    def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):  # noqa: N802, F821, UP037
        pass

    @method()
    def DisplayPinCode(self, device: "o", pincode: "s"):  # noqa: N802, F821, UP037
        pass

    @method()
    def RequestConfirmation(self, device: "o", passkey: "u"):  # noqa: N802, F821, UP037
        pass

    @method()
    def RequestAuthorization(self, device: "o"):  # noqa: N802, F821, UP037
        pass

    @method()
    def AuthorizeService(self, device: "o", uuid: "s"):  # noqa: N802, F821, UP037
        pass

    @method()
    def Cancel(self):  # noqa: N802
        pass


class LogoTronicClient:
    """Keeps one connection open and serialises read requests."""

    def __init__(
        self,
        name: str,
        passkey: int,
        esn: int,
        ble_device_callback: Callable[[], BLEDevice | None],
    ) -> None:
        self._name = name
        self._passkey = passkey
        self._esn = esn
        self._ble_device_callback = ble_device_callback
        self._client: BleakClientWithServiceCache | None = None
        self._bus: MessageBus | None = None
        self._frames = FrameBuffer()
        self._waiters: dict[int, asyncio.Future[Reply]] = {}
        self._lock = asyncio.Lock()
        self.retry_count = 0
        self.connect_count = 0
        self.last_error: str | None = None
        self.last_retry_at: dict[int, float] = {}

    @property
    def is_connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    async def _register_agent(self) -> None:
        if self._bus is not None:
            return
        bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        bus.export(AGENT_PATH, PasskeyAgent(self._passkey))
        introspection = await bus.introspect("org.bluez", "/org/bluez")
        manager = bus.get_proxy_object(
            "org.bluez", "/org/bluez", introspection
        ).get_interface("org.bluez.AgentManager1")
        with contextlib.suppress(Exception):
            await manager.call_unregister_agent(AGENT_PATH)
        await manager.call_register_agent(AGENT_PATH, "KeyboardOnly")
        await manager.call_request_default_agent(AGENT_PATH)
        self._bus = bus

    async def _unregister_agent(self) -> None:
        bus, self._bus = self._bus, None
        if bus is None:
            return
        with contextlib.suppress(Exception):
            introspection = await bus.introspect("org.bluez", "/org/bluez")
            manager = bus.get_proxy_object(
                "org.bluez", "/org/bluez", introspection
            ).get_interface("org.bluez.AgentManager1")
            await manager.call_unregister_agent(AGENT_PATH)
        bus.disconnect()

    def _on_notify(self, _sender: object, data: bytearray) -> None:
        for reply in self._frames.feed(bytes(data)):
            future = self._waiters.pop(reply.address, None)
            if future is not None and not future.done():
                future.set_result(reply)

    def _on_disconnect(self, _client: object) -> None:
        _LOGGER.debug("%s: disconnected", self._name)
        for future in self._waiters.values():
            if not future.done():
                future.set_exception(LogoTronicError("disconnected"))
        self._waiters.clear()

    async def connect(self) -> None:
        """Connect, pair and verify that the controller is commissioned."""
        if self.is_connected:
            return
        device = self._ble_device_callback()
        if device is None:
            raise LogoTronicError("controller not seen by any connectable Bluetooth adapter")
        try:
            await self._register_agent()
        except Exception as err:  # noqa: BLE001
            raise LogoTronicError(f"cannot register BlueZ passkey agent: {err}") from err

        self._frames = FrameBuffer()
        try:
            client = await establish_connection(
                BleakClientWithServiceCache,
                device,
                self._name,
                disconnected_callback=self._on_disconnect,
                max_attempts=3,
                timeout=CONNECT_TIMEOUT,
            )
        except (BleakError, TimeoutError, asyncio.TimeoutError) as err:
            raise LogoTronicError(f"connect failed: {err}") from err
        self._client = client
        self.connect_count += 1

        # The controller does not keep the bond. pair() usually hangs after the
        # passkey exchange; the link is encrypted by then, so a timeout is fine.
        with contextlib.suppress(Exception):
            await asyncio.wait_for(client.pair(), PAIR_TIMEOUT)

        try:
            await asyncio.wait_for(
                client.start_notify(NOTIFY_CHAR_UUID, self._on_notify), CONNECT_TIMEOUT
            )
            reply = await self._read_unlocked(ADDR_COMMISSIONING_DONE)
        except Exception:
            await self.disconnect()
            raise
        if reply.payload[:1] != b"\x01":
            await self.disconnect()
            raise LogoTronicError("controller is not commissioned; not polling")
        _LOGGER.debug("%s: connected and paired", self._name)

    async def disconnect(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            with contextlib.suppress(Exception):
                await client.disconnect()
        await self._unregister_agent()

    async def _read_unlocked(self, address: int) -> Reply:
        frame = build_read_frame(self._esn, address)
        for attempt in range(len(RETRY_WAITS) + 1):
            client = self._client
            if client is None or not client.is_connected:
                raise LogoTronicError("not connected")
            future: asyncio.Future[Reply] = asyncio.get_running_loop().create_future()
            self._waiters[address] = future
            try:
                await asyncio.wait_for(
                    client.write_gatt_char(WRITE_CHAR_UUID, frame, response=True),
                    WRITE_TIMEOUT,
                )
                reply = await asyncio.wait_for(future, REPLY_TIMEOUT)
            except (TimeoutError, asyncio.TimeoutError):
                self._waiters.pop(address, None)
                if attempt == len(RETRY_WAITS):
                    raise LogoTronicError(
                        f"no reply for 0x{address:04X} after {attempt + 1} attempts"
                    ) from None
                self.retry_count += 1
                self.last_retry_at[address] = time.time()
                _LOGGER.debug("%s: retry 0x%04X (attempt %s)", self._name, address, attempt + 2)
                await asyncio.sleep(RETRY_WAITS[attempt])
                continue
            except BleakError as err:
                self._waiters.pop(address, None)
                raise LogoTronicError(f"write failed: {err}") from err
            await asyncio.sleep(READ_PAUSE)
            return reply
        raise LogoTronicError("unreachable")

    async def read_many(self, addresses: Iterable[int]) -> dict[int, bytes]:
        """Read addresses; returns payloads of successful reads."""
        async with self._lock:
            if not self.is_connected:
                await self.connect()
            result: dict[int, bytes] = {}
            for address in addresses:
                reply = await self._read_unlocked(address)
                if reply.ok and reply.payload:
                    result[address] = reply.payload
                else:
                    _LOGGER.debug(
                        "%s: error reply 0x%02X for 0x%04X", self._name, reply.command, address
                    )
            return result

    async def close(self) -> None:
        async with self._lock:
            await self.disconnect()
