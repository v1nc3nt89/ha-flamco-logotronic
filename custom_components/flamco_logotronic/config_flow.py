"""Config flow for the Flamco LogoTronic integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers import selector

from .client import LogoTronicClient, LogoTronicError
from .const import (
    CONF_ESN,
    CONF_PASSKEY,
    CONF_COLD_WATER_SENSOR,
    CONF_FAST_INTERVAL,
    DEFAULT_FAST_INTERVAL,
    DOMAIN,
    MAX_FAST_INTERVAL,
    MIN_FAST_INTERVAL,
)
from .protocol import parse_esn

_LOGGER = logging.getLogger(__name__)

CREDENTIALS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PASSKEY): str,
        vol.Required(CONF_ESN): str,
    }
)


def _is_logotronic(info: BluetoothServiceInfoBleak) -> bool:
    return (info.name or "").lower().startswith("hvc ")


class LogoTronicConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a LogoTronic controller."""

    VERSION = 1

    def __init__(self) -> None:
        self._address: str | None = None
        self._name: str | None = None
        self._discovered: dict[str, str] = {}
        self._names: dict[str, str] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return LogoTronicOptionsFlow()

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._address = discovery_info.address
        self._name = discovery_info.name or discovery_info.address
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_credentials()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._address = user_input[CONF_ADDRESS]
            self._name = self._names.get(self._address, self._address)
            await self.async_set_unique_id(self._address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return await self.async_step_credentials()

        configured = self._async_current_ids(include_ignore=False)
        for info in async_discovered_service_info(self.hass, connectable=True):
            if _is_logotronic(info) and info.address not in configured:
                self._discovered[info.address] = f"{info.name} ({info.address})"
                self._names[info.address] = info.name or info.address
        if not self._discovered:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(self._discovered)}),
        )

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        assert self._address is not None
        if user_input is not None:
            passkey = user_input[CONF_PASSKEY].strip()
            esn = user_input[CONF_ESN].strip()
            try:
                esn_value = parse_esn(esn)
            except ValueError:
                errors[CONF_ESN] = "invalid_esn"
            if not (passkey.isdigit() and len(passkey) == 6):
                errors[CONF_PASSKEY] = "invalid_passkey"
            if not errors:
                address = self._address
                client = LogoTronicClient(
                    name=self._name or address,
                    passkey=int(passkey),
                    esn=esn_value,
                    ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                        self.hass, address, connectable=True
                    ),
                )
                try:
                    await client.read_many(())
                except LogoTronicError as err:
                    _LOGGER.debug("Test connection failed: %s", err)
                    errors["base"] = "cannot_connect"
                except Exception:
                    _LOGGER.exception("Unexpected error during test connection")
                    errors["base"] = "unknown"
                finally:
                    await client.close()
            if not errors:
                return self.async_create_entry(
                    title=self._name or address,
                    data={CONF_ADDRESS: address, CONF_PASSKEY: passkey, CONF_ESN: esn},
                )
        return self.async_show_form(
            step_id="credentials",
            data_schema=self.add_suggested_values_to_schema(CREDENTIALS_SCHEMA, user_input),
            errors=errors,
            description_placeholders={"name": self._name or self._address},
        )


class LogoTronicOptionsFlow(OptionsFlow):
    """Polling interval and optional cold water temperature sensor."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_FAST_INTERVAL,
                    default=options.get(CONF_FAST_INTERVAL, DEFAULT_FAST_INTERVAL),
                ): vol.All(
                    vol.Coerce(int), vol.Range(min=MIN_FAST_INTERVAL, max=MAX_FAST_INTERVAL)
                ),
                vol.Optional(CONF_COLD_WATER_SENSOR): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
                ),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, dict(options)),
        )
