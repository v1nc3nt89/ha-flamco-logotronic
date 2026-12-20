"""The Flamco LogoTronic integration (read-only, Bluetooth)."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import LogoTronicConfigEntry, LogoTronicCoordinator

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: LogoTronicConfigEntry) -> bool:
    coordinator = LogoTronicCoordinator(hass, entry)
    entry.runtime_data = coordinator
    # Do not block start-up on the first poll: pairing takes ~15 s and the
    # controller may be in use by the app. Entities become available once a
    # poll succeeds.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(
        hass, coordinator.async_refresh(), "flamco_logotronic_first_refresh"
    )
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LogoTronicConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: LogoTronicConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
