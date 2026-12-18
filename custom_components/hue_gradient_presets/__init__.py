"""Animated gradient presets for Philips Hue gradient lights on Zigbee2MQTT."""

import logging

import voluptuous as vol
from homeassistant.components import mqtt
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import service
from homeassistant.helpers.typing import ConfigType

from . import const, z2m
from .controller import GradientController
from .presets import ANIMATIONS, MAX_INTERVAL, MIN_INTERVAL

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BUTTON, Platform.SELECT, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(const.DOMAIN)

type HueGradientConfigEntry = ConfigEntry[GradientController]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    service.async_register_platform_entity_service(
        hass,
        const.DOMAIN,
        const.SERVICE_APPLY_PRESET,
        entity_domain=SELECT_DOMAIN,
        schema={
            vol.Required(const.ATTR_PRESET): cv.string,
            vol.Optional(const.ATTR_BRIGHTNESS): vol.All(vol.Coerce(int), vol.Range(1, 254)),
            vol.Optional(const.ATTR_ANIMATION): vol.In(ANIMATIONS),
            vol.Optional(const.ATTR_INTERVAL): vol.All(
                vol.Coerce(float), vol.Range(MIN_INTERVAL, MAX_INTERVAL)
            ),
        },
        func="async_apply_preset",
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HueGradientConfigEntry) -> bool:
    device = dr.async_get(hass).async_get(entry.data[const.CONF_DEVICE])
    if device is None:
        raise ConfigEntryError("The light's device was removed; delete this entry and add it again")
    light = z2m.light_entity(hass, device.id)
    if light is None:
        raise ConfigEntryError(f"{device.name} no longer has an enabled light entity")
    if not await mqtt.async_wait_for_mqtt_client(hass):
        raise ConfigEntryNotReady("MQTT is not available")
    # Looked up on every start, so a rename in Zigbee2MQTT is picked up on reload.
    topic, base = await z2m.async_resolve_topic(hass, entry.unique_id, device.name or "")
    version = await z2m.async_converters_version(hass, base) if base else None
    bridge_corrects = z2m.applies_gradient_gamma(version)
    _LOGGER.debug(
        "%s: converters %s, bridge corrects gradients: %s", topic, version, bridge_corrects
    )
    controller = GradientController(hass, entry, device, light, topic, bridge_corrects)
    entry.runtime_data = controller
    entry.async_on_unload(controller.async_start())
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HueGradientConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_entry_updated(hass: HomeAssistant, entry: HueGradientConfigEntry) -> None:
    # Preset subentries and the options both land here; no reload needed.
    await entry.runtime_data.async_entry_updated()
