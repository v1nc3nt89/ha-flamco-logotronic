"""HFC frame protocol of the Flamco LogoTronic controller (read-only subset).

Frame layout (little-endian):
    A5 5A | length u16 (whole frame) | ESN u32 | master id u16 | command u8 | address u16 | payload | CRC16

CRC is CRC-16/XMODEM over all bytes before the CRC. A reply has the same header;
an error reply has bit 0x40 set in the command byte.

This module is deliberately read-only: it can only build READ (0x01) frames,
and only for addresses in READ_ALLOWLIST. Some addresses in the controller's
address space execute commands (one of them restores factory defaults), so
unknown addresses must never be read.
"""

from __future__ import annotations

from dataclasses import dataclass
import struct

FRAME_START = b"\xa5\x5a"
MASTER_ID = 1337
CMD_READ = 0x01
ERROR_BIT = 0x40
MIN_FRAME_LEN = 15

# Addresses this integration may read. Nothing else is ever sent.
ADDR_COMMISSIONING_DONE = 0x1012
ADDR_OPERATION_MODE = 0x0050
ADDR_HEAT_DEMAND = 0x1108
ADDR_HEATING_PUMP = 0x1202
ADDR_DHW_STATE = 0x130C
ADDR_HEATING_STATE = 0x1316
ADDR_DHW_POWER = 0x209B
ADDR_DHW_TEMP = 0x2100
ADDR_DHW_FLOW = 0x2101
ADDR_DHW_VALVE = 0x2202
ADDR_PRIMARY_SUPPLY_TEMP = 0x3100
ADDR_PRIMARY_RETURN_TEMP = 0x3101
ADDR_HEATING_SUPPLY_TEMP = 0x3104
ADDR_HEATING_PRESSURE = 0x3106
ADDR_HEATING_VALVE = 0x3203

READ_ALLOWLIST: frozenset[int] = frozenset(
    {
        ADDR_COMMISSIONING_DONE,
        ADDR_OPERATION_MODE,
        ADDR_HEAT_DEMAND,
        ADDR_HEATING_PUMP,
        ADDR_DHW_STATE,
        ADDR_HEATING_STATE,
        ADDR_DHW_POWER,
        ADDR_DHW_TEMP,
        ADDR_DHW_FLOW,
        ADDR_DHW_VALVE,
        ADDR_PRIMARY_SUPPLY_TEMP,
        ADDR_PRIMARY_RETURN_TEMP,
        ADDR_HEATING_SUPPLY_TEMP,
        ADDR_HEATING_PRESSURE,
        ADDR_HEATING_VALVE,
    }
)

# Addresses polled on every update (everything except the start-up check).
POLL_ADDRESSES: tuple[int, ...] = (
    ADDR_DHW_FLOW,
    ADDR_OPERATION_MODE,
    ADDR_DHW_STATE,
    ADDR_HEATING_STATE,
    ADDR_DHW_VALVE,
    ADDR_HEATING_VALVE,
    ADDR_DHW_POWER,
    ADDR_DHW_TEMP,
    ADDR_PRIMARY_SUPPLY_TEMP,
    ADDR_PRIMARY_RETURN_TEMP,
    ADDR_HEATING_SUPPLY_TEMP,
    ADDR_HEATING_PRESSURE,
    ADDR_HEAT_DEMAND,
    ADDR_HEATING_PUMP,
)

TEMP_NOT_CONNECTED = 32767

MODE_BITS = {
    10: "maintenance",
    11: "frost_protection",
    12: "heating_active",
    13: "dhw",
    14: "dhw_active",
    15: "standby",
}

HEATING_STATES = {
    1: "idle",
    5: "regulating",
    7: "transition",
    8: "paused_dhw_priority",
    9: "starting",
}

DHW_STATES = {1: "idle", 2: "tapping"}


def crc16_xmodem(data: bytes) -> int:
    """CRC-16/XMODEM (poly 0x1021, init 0, no reflection)."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def parse_esn(esn: str) -> int:
    """Parse the ESN as shown by the app / QR label (8 hex characters)."""
    value = esn.strip().lower().removeprefix("0x")
    if len(value) != 8:
        raise ValueError("ESN must be 8 hexadecimal characters")
    return int(value, 16)


def build_read_frame(esn: int, address: int) -> bytes:
    """Build a READ frame. Refuses any address outside the allowlist."""
    if address not in READ_ALLOWLIST:
        raise ValueError(f"address 0x{address:04X} is not in the read allowlist")
    body = struct.pack("<IHBH", esn, MASTER_ID, CMD_READ, address)
    frame = FRAME_START + struct.pack("<H", len(body) + 6) + body
    return frame + struct.pack("<H", crc16_xmodem(frame))


@dataclass(frozen=True)
class Reply:
    """A decoded reply frame."""

    command: int
    address: int
    payload: bytes

    @property
    def ok(self) -> bool:
        return self.command == CMD_READ and not self.command & ERROR_BIT


class FrameBuffer:
    """Reassembles reply frames from BLE notification chunks."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> list[Reply]:
        self._buf.extend(data)
        replies: list[Reply] = []
        while len(self._buf) >= 4 and self._buf[:2] == FRAME_START:
            length = struct.unpack("<H", self._buf[2:4])[0]
            if length < MIN_FRAME_LEN:
                self._buf.clear()
                break
            if len(self._buf) < length:
                break
            frame = bytes(self._buf[:length])
            del self._buf[:length]
            if crc16_xmodem(frame[:-2]) != struct.unpack("<H", frame[-2:])[0]:
                continue
            replies.append(
                Reply(
                    command=frame[10],
                    address=struct.unpack("<H", frame[11:13])[0],
                    payload=frame[13:-2],
                )
            )
        if self._buf and self._buf[:2] != FRAME_START:
            self._buf.clear()
        return replies


def _uint(payload: bytes, size: int) -> int | None:
    if len(payload) < size:
        return None
    return int.from_bytes(payload[:size], "little")


def decode_temperature(payload: bytes) -> float | None:
    if len(payload) < 2:
        return None
    value = struct.unpack("<h", payload[:2])[0]
    return None if value == TEMP_NOT_CONNECTED else round(value / 100, 2)


def decode_flow_l_min(payload: bytes) -> float | None:
    value = _uint(payload, 4)
    return None if value is None else round(value / 60000, 2)


def decode_percent10(payload: bytes) -> float | None:
    value = _uint(payload, 2)
    return None if value is None else round(value / 10, 1)


def decode_u16(payload: bytes) -> int | None:
    return _uint(payload, 2)


def decode_small(payload: bytes) -> int | None:
    """Integer of whatever length the controller returned (1, 2 or 4 bytes)."""
    if not payload:
        return None
    return int.from_bytes(payload[:4], "little")


def mode_flags(value: int) -> list[str]:
    return [name for bit, name in MODE_BITS.items() if value >> bit & 1]


def mode_status(value: int) -> str:
    """Summarise the operation-mode bitmask into one status."""
    if value >> 14 & 1:
        return "dhw"
    if value >> 12 & 1:
        return "heating"
    if value >> 10 & 1:
        return "maintenance"
    if value >> 11 & 1:
        return "frost_protection"
    if value >> 15 & 1:
        return "standby"
    return "unknown"
