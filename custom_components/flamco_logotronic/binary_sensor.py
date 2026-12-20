"""Binary sensors for the Flamco LogoTronic integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .coordinator import LogoTronicConfigEntry, LogoTronicCoordinator
from .entity import LogoTronicEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class LogoTronicBinaryDescription(BinarySensorEntityDescription):
    """Binary sensor derived from one or more raw values."""

    addresses: tuple[int, ...]
    is_on_fn: Callable[[dict[int, bytes]], bool | None]


def _tapping(raw: dict[int, bytes]) -> bool | None:
    flow = p.decode_flow_l_min(raw.get(p.ADDR_DHW_FLOW, b""))
    state = p.decode_small(raw.get(p.ADDR_DHW_STATE, b""))
    if flow is None and state is None:
        return None
    return bool(flow) or state == 2


def _heating(raw: dict[int, bytes]) -> bool | None:
    valve = p.decode_percent10(raw.get(p.ADDR_HEATING_VALVE, b""))
    state = p.decode_small(raw.get(p.ADDR_HEATING_STATE, b""))
    if valve is None and state is None:
        return None
    return bool(valve) or state == 5


def _flag(address: int) -> Callable[[dict[int, bytes]], bool | None]:
    def is_on(raw: dict[int, bytes]) -> bool | None:
        value = p.decode_small(raw.get(address, b""))
        return None if value is None else value != 0

    return is_on


BINARY_SENSORS: tuple[LogoTronicBinaryDescription, ...] = (
    LogoTronicBinaryDescription(
        key="tapping",
        translation_key="tapping",
        addresses=(p.ADDR_DHW_FLOW, p.ADDR_DHW_STATE),
        is_on_fn=_tapping,
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    LogoTronicBinaryDescription(
        key="heating",
        translation_key="heating",
        addresses=(p.ADDR_HEATING_VALVE, p.ADDR_HEATING_STATE),
        is_on_fn=_heating,
        device_class=BinarySensorDeviceClass.HEAT,
    ),
    LogoTronicBinaryDescription(
        key="heat_demand",
        translation_key="heat_demand",
        addresses=(p.ADDR_HEAT_DEMAND,),
        is_on_fn=_flag(p.ADDR_HEAT_DEMAND),
    ),
    LogoTronicBinaryDescription(
        key="heating_pump",
        translation_key="heating_pump",
        addresses=(p.ADDR_HEATING_PUMP,),
        is_on_fn=_flag(p.ADDR_HEATING_PUMP),
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LogoTronicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(LogoTronicBinarySensor(coordinator, d) for d in BINARY_SENSORS)


class LogoTronicBinarySensor(LogoTronicEntity, BinarySensorEntity):
    """On/off state derived from controller values."""

    entity_description: LogoTronicBinaryDescription

    def __init__(
        self, coordinator: LogoTronicCoordinator, description: LogoTronicBinaryDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        return None if data is None else self.entity_description.is_on_fn(data.raw)

    @property
    def available(self) -> bool:
        return super().available and self.is_on is not None
