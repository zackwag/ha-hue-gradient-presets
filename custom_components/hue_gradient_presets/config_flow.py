"""Config flow: pick a Zigbee2MQTT gradient light."""

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    TextSelector,
)

from .const import CONF_LIGHT, CONF_LINEARIZE, CONF_TOPIC, DOMAIN

LINEARIZE_SCHEMA = vol.Schema({vol.Required(CONF_LINEARIZE, default=True): BooleanSelector()})

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_LIGHT): EntitySelector(
            EntitySelectorConfig(domain="light", integration="mqtt")
        ),
        vol.Optional(CONF_TOPIC): TextSelector(),
    }
).extend(LINEARIZE_SCHEMA.schema)


class HueGradientPresetsConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            light = user_input[CONF_LIGHT]
            await self.async_set_unique_id(light)
            self._abort_if_unique_id_configured()
            topic = (user_input.get(CONF_TOPIC) or self._default_topic(light) or "").rstrip("/")
            if not topic:
                errors[CONF_TOPIC] = "topic_required"
            else:
                state = self.hass.states.get(light)
                return self.async_create_entry(
                    title=state.name if state else light,
                    data={CONF_LIGHT: light, CONF_TOPIC: topic},
                    options={CONF_LINEARIZE: user_input[CONF_LINEARIZE]},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    def _default_topic(self, light: str) -> str | None:
        # Zigbee2MQTT names the HA device after the device's friendly name, which
        # is also its topic under the default `zigbee2mqtt` base topic.
        device = async_entity_id_to_device(self.hass, light)
        if device is None or not device.name:
            return None
        return f"zigbee2mqtt/{device.name}"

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
