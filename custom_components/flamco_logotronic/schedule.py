"""Which addresses to read in a polling round.

The operation-mode register (0x0050) is read every round. It changes at the
same moment as (or before) the hot water flow and the heating valve, so it is
used as the trigger: while tapping or heating, the values that matter are read
every round; in standby the rest is read every 30 or 60 seconds. On every
change of the mode, everything is read once so start and end values are known.

Pure Python (no Home Assistant imports) so it can be unit tested.
"""

from __future__ import annotations

from collections.abc import Mapping

from . import protocol as p

MODE_DHW_ACTIVE = 1 << 14
MODE_HEAT_ACTIVE = 1 << 12

EVERY_ROUND = 0.0

DHW_FAST = frozenset(
    {
        p.ADDR_DHW_FLOW,
        p.ADDR_DHW_TEMP,
        p.ADDR_DHW_VALVE,
        p.ADDR_DHW_POWER,
        p.ADDR_PRIMARY_SUPPLY_TEMP,
        p.ADDR_PRIMARY_RETURN_TEMP,
    }
)
HEAT_FAST = frozenset(
    {
        p.ADDR_HEATING_VALVE,
        p.ADDR_HEATING_SUPPLY_TEMP,
        p.ADDR_PRIMARY_SUPPLY_TEMP,
        p.ADDR_PRIMARY_RETURN_TEMP,
        p.ADDR_HEATING_STATE,
    }
)
HEAT_10S = frozenset({p.ADDR_HEATING_PRESSURE, p.ADDR_HEATING_PUMP})
STANDBY_30S = frozenset(
    {p.ADDR_PRIMARY_SUPPLY_TEMP, p.ADDR_PRIMARY_RETURN_TEMP, p.ADDR_DHW_TEMP}
)

# Everything besides the mode register; read at least every 60 s.
SCHEDULED: tuple[int, ...] = (
    p.ADDR_DHW_FLOW,
    p.ADDR_DHW_TEMP,
    p.ADDR_DHW_VALVE,
    p.ADDR_DHW_POWER,
    p.ADDR_PRIMARY_SUPPLY_TEMP,
    p.ADDR_PRIMARY_RETURN_TEMP,
    p.ADDR_HEATING_VALVE,
    p.ADDR_HEATING_SUPPLY_TEMP,
    p.ADDR_HEATING_STATE,
    p.ADDR_HEATING_PRESSURE,
    p.ADDR_HEATING_PUMP,
    p.ADDR_DHW_STATE,
)
SLOWEST = 60.0


def is_dhw(mode: int) -> bool:
    return bool(mode & MODE_DHW_ACTIVE)


def is_heating(mode: int) -> bool:
    """Space heating is being delivered (demand present and not paused for hot water)."""
    return bool(mode & MODE_HEAT_ACTIVE) and not is_dhw(mode)


def interval_for(address: int, mode: int) -> float:
    """Seconds between reads of an address in the given mode (0 = every round)."""
    if is_dhw(mode):
        return EVERY_ROUND if address in DHW_FAST else SLOWEST
    if is_heating(mode):
        if address in HEAT_FAST:
            return EVERY_ROUND
        return 10.0 if address in HEAT_10S else SLOWEST
    return 30.0 if address in STANDBY_30S else SLOWEST


def due_addresses(
    mode: int, previous_mode: int | None, last_read: Mapping[int, float], now: float
) -> list[int]:
    """Addresses to read this round, after the mode register has been read."""
    if previous_mode is None or mode != previous_mode:
        return list(SCHEDULED)
    return [
        address
        for address in SCHEDULED
        if now - last_read.get(address, float("-inf")) >= interval_for(address, mode) - 0.05
    ]
