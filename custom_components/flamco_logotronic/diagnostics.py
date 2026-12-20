"""Diagnostics for the Flamco LogoTronic integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant

from .const import CONF_ESN, CONF_PASSKEY
from .coordinator import LogoTronicConfigEntry

TO_REDACT = {CONF_ADDRESS, CONF_PASSKEY, CONF_ESN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LogoTronicConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    client = coordinator.client
    data = coordinator.data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "paused": coordinator.paused,
        "last_update_success": coordinator.last_update_success,
        "connected": client.is_connected,
        "connect_count": client.connect_count,
        "retry_count": client.retry_count,
        "last_retry_at": {f"0x{a:04X}": t for a, t in client.last_retry_at.items()},
        "raw": {} if data is None else {f"0x{a:04X}": v.hex() for a, v in data.raw.items()},
    }
