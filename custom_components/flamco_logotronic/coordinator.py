"""Data update coordinator for the Flamco LogoTronic integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import logging
import time

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_conversion import TemperatureConverter
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import protocol as p
from .client import LogoTronicClient, LogoTronicError
from .const import (
    CONF_COLD_WATER_SENSOR,
    CONF_ESN,
    CONF_FAST_INTERVAL,
    CONF_PASSKEY,
    DEFAULT_COLD_WATER_TEMP,
    DEFAULT_FAST_INTERVAL,
    DOMAIN,
    MAX_FAILED_ROUNDS,
    MAX_INTEGRATION_GAP,
)
from .schedule import due_addresses, is_dhw

_LOGGER = logging.getLogger(__name__)

# Specific heat of water in kJ/(kg·K); the flow sensor is in the cold water
# supply, so 1 litre ≈ 1 kg.
WATER_HEAT_CAPACITY = 4.186

type LogoTronicConfigEntry = ConfigEntry[LogoTronicCoordinator]


@dataclass
class LogoTronicData:
    """Latest raw payloads (kept between rounds) and calculated values."""

    raw: dict[int, bytes] = field(default_factory=dict)
    mode: int | None = None
    dhw_power_calc: float | None = None  # kW
    dhw_energy: float | None = None  # kWh, running total


class LogoTronicCoordinator(DataUpdateCoordinator[LogoTronicData]):
    """Polls the controller over one persistent BLE connection.

    Every round reads the operation mode; the schedule decides which other
    addresses are due. Values that were not read this round keep their last
    value.
    """

    config_entry: LogoTronicConfigEntry

    def __init__(self, hass: HomeAssistant, entry: LogoTronicConfigEntry) -> None:
        interval = entry.options.get(CONF_FAST_INTERVAL, DEFAULT_FAST_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
            always_update=False,
        )
        self.address: str = entry.data[CONF_ADDRESS]
        # Manual value, set by the cold water temperature number entity.
        self.cold_water_setting: float = DEFAULT_COLD_WATER_TEMP
        self.cold_water_sensor: str | None = entry.options.get(CONF_COLD_WATER_SENSOR) or None
        self.paused = False
        self.client = LogoTronicClient(
            name=entry.title,
            passkey=int(entry.data[CONF_PASSKEY]),
            esn=p.parse_esn(entry.data[CONF_ESN]),
            ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                hass, self.address, connectable=True
            ),
        )
        self._raw: dict[int, bytes] = {}
        self._last_read: dict[int, float] = {}
        self._mode: int | None = None
        self._failed_rounds = 0
        self._energy: float | None = None
        self._power: float | None = None
        self._power_at: float | None = None

    @property
    def cold_water_from_sensor(self) -> float | None:
        """Cold water temperature from the selected sensor, in °C, if usable."""
        if not self.cold_water_sensor:
            return None
        state = self.hass.states.get(self.cold_water_sensor)
        if state is None:
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        unit = state.attributes.get("unit_of_measurement")
        if unit and unit != UnitOfTemperature.CELSIUS:
            try:
                value = TemperatureConverter.convert(value, unit, UnitOfTemperature.CELSIUS)
            except Exception:  # noqa: BLE001
                return None
        return value

    @property
    def cold_water_temp(self) -> float:
        """Selected sensor if it has a value, otherwise the manual setting."""
        from_sensor = self.cold_water_from_sensor
        return self.cold_water_setting if from_sensor is None else from_sensor

    def restore_energy(self, value: float) -> None:
        """Called by the energy sensor with its last stored total."""
        self._energy = value + (self._energy or 0.0)

    async def _async_update_data(self) -> LogoTronicData:
        if self.paused:
            return self.data or LogoTronicData()
        try:
            await self._poll_round()
        except LogoTronicError as err:
            await self.client.close()
            self._mode = None  # read everything after reconnecting
            self._close_power_interval(time.monotonic(), None)
            self._failed_rounds += 1
            if self.data is not None and self._failed_rounds < MAX_FAILED_ROUNDS:
                _LOGGER.debug("Round failed (%s), keeping last values", err)
                return self.data
            raise UpdateFailed(str(err)) from err
        self._failed_rounds = 0
        return LogoTronicData(
            raw=dict(self._raw),
            mode=self._mode,
            dhw_power_calc=self._power,
            dhw_energy=self._energy,
        )

    async def _poll_round(self) -> None:
        mode_raw = await self.client.read_many((p.ADDR_OPERATION_MODE,))
        payload = mode_raw.get(p.ADDR_OPERATION_MODE)
        if payload is None:
            raise LogoTronicError("no operation mode")
        now = time.monotonic()
        mode = p.decode_u16(payload) or 0
        self._store(p.ADDR_OPERATION_MODE, payload, now)

        due = due_addresses(mode, self._mode, self._last_read, now)
        if due:
            values = await self.client.read_many(due)
            now = time.monotonic()
            for address, value in values.items():
                self._store(address, value, now)
        self._mode = mode
        self._update_power(now, mode, due)

    def _store(self, address: int, payload: bytes, now: float) -> None:
        self._raw[address] = payload
        self._last_read[address] = now

    def _update_power(self, now: float, mode: int, read: list[int]) -> None:
        """Calculated hot water power from flow and T4, integrated to kWh."""
        if not is_dhw(mode):
            self._close_power_interval(now, 0.0)
            return
        if p.ADDR_DHW_FLOW not in read or p.ADDR_DHW_TEMP not in read:
            return
        flow = p.decode_flow_l_min(self._raw.get(p.ADDR_DHW_FLOW, b""))
        t4 = p.decode_temperature(self._raw.get(p.ADDR_DHW_TEMP, b""))
        if flow is None or t4 is None:
            self._close_power_interval(now, None)
            return
        power = flow / 60 * WATER_HEAT_CAPACITY * max(t4 - self.cold_water_temp, 0.0)
        self._close_power_interval(now, round(power, 2))

    def _close_power_interval(self, now: float, new_power: float | None) -> None:
        """Add the energy of the interval since the last sample, then start a new one."""
        if self._power is not None and self._power_at is not None:
            dt = now - self._power_at
            if 0 < dt <= MAX_INTEGRATION_GAP and self._power > 0:
                self._energy = (self._energy or 0.0) + self._power * dt / 3600
        if self._energy is None and new_power is not None:
            self._energy = 0.0
        self._power = new_power
        self._power_at = now if new_power is not None else None

    async def async_set_paused(self, paused: bool) -> None:
        """Pause polling and release the connection (e.g. to use the Flamconnect app)."""
        self.paused = paused
        if paused:
            self._close_power_interval(time.monotonic(), None)
            self._mode = None
            await self.client.close()
            self.async_update_listeners()
        else:
            await self.async_request_refresh()

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        await self.client.close()
