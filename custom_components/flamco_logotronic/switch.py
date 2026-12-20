"""Switch to pause the connection, so the Flamconnect app can connect."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import LogoTronicConfigEntry, LogoTronicCoordinator
from .entity import LogoTronicEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LogoTronicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([LogoTronicPauseSwitch(entry.runtime_data)])


class LogoTronicPauseSwitch(LogoTronicEntity, SwitchEntity, RestoreEntity):
    """When on, polling stops and the Bluetooth connection is released."""

    _attr_translation_key = "pause"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: LogoTronicCoordinator) -> None:
        super().__init__(coordinator, "pause")

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self.coordinator.paused

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state == STATE_ON:
            await self.coordinator.async_set_paused(True)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_paused(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_paused(False)
        self.async_write_ha_state()
