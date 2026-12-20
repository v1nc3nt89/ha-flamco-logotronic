"""Cold water temperature used for the calculated hot water power."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberMode, RestoreNumber
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DEFAULT_COLD_WATER_TEMP, MAX_COLD_WATER_TEMP, MIN_COLD_WATER_TEMP
from .coordinator import LogoTronicConfigEntry, LogoTronicCoordinator
from .entity import LogoTronicEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LogoTronicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([LogoTronicColdWaterNumber(entry.runtime_data)])


class LogoTronicColdWaterNumber(LogoTronicEntity, RestoreNumber):
    """Manual cold water temperature; used when no cold water sensor is selected
    or that sensor has no value. Stored locally, never sent to the controller."""

    _attr_translation_key = "cold_water_temperature"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = MIN_COLD_WATER_TEMP
    _attr_native_max_value = MAX_COLD_WATER_TEMP
    _attr_native_step = 0.1
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: LogoTronicCoordinator) -> None:
        super().__init__(coordinator, "cold_water_temperature")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self.coordinator.cold_water_setting = float(last.native_value)
        else:
            self.coordinator.cold_water_setting = DEFAULT_COLD_WATER_TEMP

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> float:
        return self.coordinator.cold_water_setting

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.cold_water_setting = round(value, 1)
        self.async_write_ha_state()
