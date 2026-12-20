"""Sensors for the Flamco LogoTronic integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfPower,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .coordinator import LogoTronicConfigEntry, LogoTronicCoordinator
from .entity import LogoTronicEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class LogoTronicSensorDescription(SensorEntityDescription):
    """Describes a sensor read from one controller address."""

    address: int
    value_fn: Callable[[bytes], Any]
    attrs_fn: Callable[[bytes], dict[str, Any]] | None = None


def _temperature(key: str, address: int) -> LogoTronicSensorDescription:
    return LogoTronicSensorDescription(
        key=key,
        translation_key=key,
        address=address,
        value_fn=p.decode_temperature,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
    )


def _valve(key: str, address: int) -> LogoTronicSensorDescription:
    return LogoTronicSensorDescription(
        key=key,
        translation_key=key,
        address=address,
        value_fn=p.decode_percent10,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
    )


def _enum(mapping: dict[int, str]) -> Callable[[bytes], str | None]:
    def decode(payload: bytes) -> str | None:
        value = p.decode_small(payload)
        return None if value is None else mapping.get(value)

    return decode


def _raw(payload: bytes) -> dict[str, Any]:
    return {"raw": p.decode_small(payload)}


def _mode_value(payload: bytes) -> str | None:
    value = p.decode_u16(payload)
    return None if value is None else p.mode_status(value)


def _mode_attrs(payload: bytes) -> dict[str, Any]:
    value = p.decode_u16(payload) or 0
    return {"raw": f"0x{value:04X}", "flags": p.mode_flags(value)}


SENSORS: tuple[LogoTronicSensorDescription, ...] = (
    _temperature("primary_supply_temperature", p.ADDR_PRIMARY_SUPPLY_TEMP),
    _temperature("primary_return_temperature", p.ADDR_PRIMARY_RETURN_TEMP),
    _temperature("dhw_temperature", p.ADDR_DHW_TEMP),
    _temperature("heating_supply_temperature", p.ADDR_HEATING_SUPPLY_TEMP),
    LogoTronicSensorDescription(
        key="heating_pressure",
        translation_key="heating_pressure",
        address=p.ADDR_HEATING_PRESSURE,
        value_fn=p.decode_u16,
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.MBAR,
        suggested_unit_of_measurement=UnitOfPressure.BAR,
        suggested_display_precision=2,
    ),
    LogoTronicSensorDescription(
        key="dhw_flow",
        translation_key="dhw_flow",
        address=p.ADDR_DHW_FLOW,
        value_fn=p.decode_flow_l_min,
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
        suggested_display_precision=2,
    ),
    LogoTronicSensorDescription(
        key="dhw_power",
        translation_key="dhw_power",
        address=p.ADDR_DHW_POWER,
        value_fn=p.decode_small,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
    ),
    _valve("dhw_valve", p.ADDR_DHW_VALVE),
    _valve("heating_valve", p.ADDR_HEATING_VALVE),
    LogoTronicSensorDescription(
        key="status",
        translation_key="status",
        address=p.ADDR_OPERATION_MODE,
        value_fn=_mode_value,
        attrs_fn=_mode_attrs,
        device_class=SensorDeviceClass.ENUM,
        options=["dhw", "heating", "standby", "frost_protection", "maintenance", "unknown"],
    ),
    LogoTronicSensorDescription(
        key="heating_state",
        translation_key="heating_state",
        address=p.ADDR_HEATING_STATE,
        value_fn=_enum(p.HEATING_STATES),
        attrs_fn=_raw,
        device_class=SensorDeviceClass.ENUM,
        options=list(p.HEATING_STATES.values()),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    LogoTronicSensorDescription(
        key="dhw_state",
        translation_key="dhw_state",
        address=p.ADDR_DHW_STATE,
        value_fn=_enum(p.DHW_STATES),
        attrs_fn=_raw,
        device_class=SensorDeviceClass.ENUM,
        options=list(p.DHW_STATES.values()),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LogoTronicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(LogoTronicSensor(coordinator, desc) for desc in SENSORS)


class LogoTronicSensor(LogoTronicEntity, SensorEntity):
    """A value read from the controller."""

    entity_description: LogoTronicSensorDescription

    def __init__(
        self, coordinator: LogoTronicCoordinator, description: LogoTronicSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def _payload(self) -> bytes | None:
        data = self.coordinator.data
        return None if data is None else data.raw.get(self.entity_description.address)

    @property
    def available(self) -> bool:
        return super().available and self._payload is not None

    @property
    def native_value(self) -> Any:
        payload = self._payload
        return None if payload is None else self.entity_description.value_fn(payload)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        payload = self._payload
        if payload is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(payload)
