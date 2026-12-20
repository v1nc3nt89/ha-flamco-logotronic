"""Tests for the frame protocol (no Home Assistant needed)."""

import importlib.util
from pathlib import Path
import sys

import pytest

_spec = importlib.util.spec_from_file_location(
    "protocol",
    Path(__file__).parents[1] / "custom_components" / "flamco_logotronic" / "protocol.py",
)
p = importlib.util.module_from_spec(_spec)
sys.modules["protocol"] = p
_spec.loader.exec_module(p)

# Example ESN and frames from the protocol documentation (not a real device).
ESN = 0x12345678


def test_crc_check_value():
    # CRC-16/XMODEM check value for "123456789"
    assert p.crc16_xmodem(b"123456789") == 0x31C3


def test_read_frame_layout():
    frame = p.build_read_frame(ESN, p.ADDR_DHW_TEMP)
    assert frame[:2] == b"\xa5\x5a"
    assert int.from_bytes(frame[2:4], "little") == len(frame) == 15
    assert int.from_bytes(frame[4:8], "little") == ESN
    assert int.from_bytes(frame[8:10], "little") == 1337
    assert frame[10] == p.CMD_READ
    assert int.from_bytes(frame[11:13], "little") == p.ADDR_DHW_TEMP
    assert p.crc16_xmodem(frame[:-2]) == int.from_bytes(frame[-2:], "little")


def test_unknown_address_refused():
    for address in (0x0000, 0x0007, 0x0009, 0x0012, 0x0020, 0x2006):
        with pytest.raises(ValueError):
            p.build_read_frame(ESN, address)


def test_poll_addresses_allowed():
    assert set(p.POLL_ADDRESSES) <= p.READ_ALLOWLIST


def _reply(address: int, payload: bytes, command: int = p.CMD_READ) -> bytes:
    body = ESN.to_bytes(4, "little") + (1337).to_bytes(2, "little")
    body += bytes([command]) + address.to_bytes(2, "little") + payload
    frame = b"\xa5\x5a" + (len(body) + 6).to_bytes(2, "little") + body
    return frame + p.crc16_xmodem(frame).to_bytes(2, "little")


def test_frame_buffer_split_and_decode():
    data = _reply(p.ADDR_DHW_TEMP, (3698).to_bytes(2, "little"))
    buf = p.FrameBuffer()
    assert buf.feed(data[:7]) == []
    (reply,) = buf.feed(data[7:])
    assert reply.ok and reply.address == p.ADDR_DHW_TEMP
    assert p.decode_temperature(reply.payload) == 36.98


def test_error_reply_and_bad_crc():
    buf = p.FrameBuffer()
    (reply,) = buf.feed(_reply(p.ADDR_DHW_TEMP, b"", command=0x41))
    assert not reply.ok
    bad = bytearray(_reply(p.ADDR_DHW_TEMP, b"\x00\x00"))
    bad[-1] ^= 0xFF
    assert buf.feed(bytes(bad)) == []


def test_decoders():
    assert p.decode_temperature((32767).to_bytes(2, "little")) is None
    assert p.decode_temperature((-150).to_bytes(2, "little", signed=True)) == -1.5
    assert p.decode_flow_l_min((270000).to_bytes(4, "little")) == 4.5
    assert p.decode_percent10((495).to_bytes(2, "little")) == 49.5
    assert p.mode_status(0x8000) == "standby"
    assert p.mode_status(0x4000) == "dhw"
    assert p.mode_status(0x5000) == "dhw"
    assert p.mode_status(0x1000) == "heating"
    assert p.mode_flags(0x5000) == ["heating_active", "dhw_active"]


def test_parse_esn():
    assert p.parse_esn("12345678") == 0x12345678
    assert p.parse_esn("0x1234ABCD") == 0x1234ABCD
    with pytest.raises(ValueError):
        p.parse_esn("1234")
