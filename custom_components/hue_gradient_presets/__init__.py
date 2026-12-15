"""Animated gradient presets for Philips Hue gradient lights on Zigbee2MQTT."""

import voluptuous as vol
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service
from homeassistant.helpers.typing import ConfigType

from . import const
from .controller import GradientController
from .presets import ANIMATIONS, PRESETS

PLATFORMS = [Platform.SELECT, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(const.DOMAIN)

type HueGradientConfigEntry = ConfigEntry[GradientController]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    service.async_register_platform_entity_service(
        hass,
        const.DOMAIN,
        const.SERVICE_APPLY_PRESET,
        entity_domain=SELECT_DOMAIN,
        schema={
            vol.Required(const.ATTR_PRESET): vol.In(list(PRESETS)),
            vol.Optional(const.ATTR_BRIGHTNESS): vol.All(vol.Coerce(int), vol.Range(1, 254)),
            vol.Optional(const.ATTR_ANIMATION): vol.In(ANIMATIONS),
        },
        func="async_apply_preset",
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HueGradientConfigEntry) -> bool:
    controller = GradientController(hass, entry)
    entry.runtime_data = controller
    entry.async_on_unload(controller.async_start())
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HueGradientConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
