"""Data update coordinator for the Flamco LogoTronic integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import logging

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import LogoTronicClient, LogoTronicError
from .const import (
    CONF_ESN,
    CONF_PASSKEY,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .protocol import POLL_ADDRESSES, parse_esn

_LOGGER = logging.getLogger(__name__)

type LogoTronicConfigEntry = ConfigEntry[LogoTronicCoordinator]


@dataclass
class LogoTronicData:
    """Raw payloads of the last successful poll, keyed by address."""

    raw: dict[int, bytes] = field(default_factory=dict)


class LogoTronicCoordinator(DataUpdateCoordinator[LogoTronicData]):
    """Polls the controller over one persistent BLE connection."""

    config_entry: LogoTronicConfigEntry

    def __init__(self, hass: HomeAssistant, entry: LogoTronicConfigEntry) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.address: str = entry.data[CONF_ADDRESS]
        self.paused = False
        self.client = LogoTronicClient(
            name=entry.title,
            passkey=int(entry.data[CONF_PASSKEY]),
            esn=parse_esn(entry.data[CONF_ESN]),
            ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                hass, self.address, connectable=True
            ),
        )

    async def _async_update_data(self) -> LogoTronicData:
        if self.paused:
            return self.data or LogoTronicData()
        try:
            raw = await self.client.read_many(POLL_ADDRESSES)
        except LogoTronicError as err:
            await self.client.close()
            raise UpdateFailed(str(err)) from err
        return LogoTronicData(raw=raw)

    async def async_set_paused(self, paused: bool) -> None:
        """Pause polling and release the connection (e.g. to use the Flamconnect app)."""
        self.paused = paused
        if paused:
            await self.client.close()
            self.async_update_listeners()
        else:
            await self.async_request_refresh()

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        await self.client.close()
