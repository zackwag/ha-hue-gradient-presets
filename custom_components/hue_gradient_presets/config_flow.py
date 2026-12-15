"""Config flow: pick a Zigbee2MQTT gradient light's device."""

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.selector import (
    BooleanSelector,
    DeviceSelector,
    DeviceSelectorConfig,
    EntityFilterSelectorConfig,
)

from . import z2m
from .const import CONF_DEVICE, CONF_LINEARIZE, DOMAIN

LINEARIZE_SCHEMA = vol.Schema({vol.Required(CONF_LINEARIZE, default=True): BooleanSelector()})

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_DEVICE): DeviceSelector(
            DeviceSelectorConfig(
                integration="mqtt", entity=EntityFilterSelectorConfig(domain="light")
            )
        ),
    }
).extend(LINEARIZE_SCHEMA.schema)


class HueGradientPresetsConfigFlow(ConfigFlow, domain=DOMAIN):
    # 2: stores the device; 0.1.0's entries (light entity + topic) are version 1.
    VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            device = dr.async_get(self.hass).async_get(user_input[CONF_DEVICE])
            ieee = z2m.ieee_address(device) if device else None
            if device is None or ieee is None:
                errors[CONF_DEVICE] = "not_zigbee2mqtt"
            elif z2m.light_entity(self.hass, device.id) is None:
                errors[CONF_DEVICE] = "no_light"
            elif not z2m.has_gradient(self.hass, device.id, ieee):
                errors[CONF_DEVICE] = "no_gradient"
            else:
                await self.async_set_unique_id(ieee)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=device.name_by_user or device.name or ieee,
                    data={CONF_DEVICE: device.id},
                    options={CONF_LINEARIZE: user_input[CONF_LINEARIZE]},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "OptionsFlowHandler":
        return OptionsFlowHandler()


class OptionsFlowHandler(OptionsFlowWithReload):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                LINEARIZE_SCHEMA, self.config_entry.options
            ),
        )
