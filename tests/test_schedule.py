"""Tests for the polling schedule."""

from flamco_logotronic import protocol as p
from flamco_logotronic import schedule as s

STANDBY, DHW, HEAT, DHW_WITH_DEMAND = 0x8000, 0x4000, 0x1000, 0x5000


def test_scheduled_addresses_are_allowed():
    assert set(s.SCHEDULED) <= p.READ_ALLOWLIST
    assert p.ADDR_OPERATION_MODE in p.READ_ALLOWLIST


def test_mode_change_reads_everything():
    assert s.due_addresses(DHW, STANDBY, {}, 0.0) == list(s.SCHEDULED)
    assert s.due_addresses(STANDBY, None, {}, 0.0) == list(s.SCHEDULED)


def _all_read_at(t: float) -> dict[int, float]:
    return dict.fromkeys(s.SCHEDULED, t)


def test_tapping_reads_tap_values_every_round():
    due = set(s.due_addresses(DHW, DHW, _all_read_at(0.0), 1.0))
    assert due == set(s.DHW_FAST)
    assert set(s.due_addresses(DHW_WITH_DEMAND, DHW_WITH_DEMAND, _all_read_at(0.0), 1.0)) == set(s.DHW_FAST)


def test_heating_schedule():
    last = _all_read_at(0.0)
    assert set(s.due_addresses(HEAT, HEAT, last, 1.0)) == set(s.HEAT_FAST)
    assert set(s.due_addresses(HEAT, HEAT, last, 10.0)) == set(s.HEAT_FAST | s.HEAT_10S)
    assert p.ADDR_DHW_STATE in s.due_addresses(HEAT, HEAT, last, 60.0)


def test_standby_schedule():
    last = _all_read_at(0.0)
    assert s.due_addresses(STANDBY, STANDBY, last, 1.0) == []
    assert set(s.due_addresses(STANDBY, STANDBY, last, 30.0)) == set(s.STANDBY_30S)
    assert set(s.due_addresses(STANDBY, STANDBY, last, 60.0)) == set(s.SCHEDULED)
    assert p.ADDR_HEATING_PRESSURE not in s.STANDBY_30S


def test_mode_helpers():
    assert s.is_dhw(DHW_WITH_DEMAND) and not s.is_heating(DHW_WITH_DEMAND)
    assert s.is_heating(HEAT) and not s.is_dhw(HEAT)
    assert not s.is_dhw(STANDBY) and not s.is_heating(STANDBY)
