"""Builds Zigbee2MQTT-shaped devices in the registries."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

IEEE = "0x0017880100000001"


def add_z2m_device(
    hass: HomeAssistant,
    name: str = "Tree",
    ieee: str = IEEE,
    gradient: bool = True,
    light: bool = True,
    identifier_prefix: str = "zigbee2mqtt_",
) -> str:
    """Adds a device the way Zigbee2MQTT discovery does; returns its id."""
    mqtt_entries = hass.config_entries.async_entries("mqtt")
    if mqtt_entries:
        mqtt_entry = mqtt_entries[0]
    else:
        mqtt_entry = MockConfigEntry(domain="mqtt")
        mqtt_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=mqtt_entry.entry_id,
        identifiers={("mqtt", f"{identifier_prefix}{ieee}")},
        name=name,
    )
    registry = er.async_get(hass)
    if light:
        registry.async_get_or_create(
            "light",
            "mqtt",
            f"{ieee}_light_zigbee2mqtt",
            device_id=device.id,
            suggested_object_id="tree",
            config_entry=mqtt_entry,
        )
    if gradient:
        registry.async_get_or_create(
            "sensor",
            "mqtt",
            f"{ieee}_gradient_zigbee2mqtt",
            device_id=device.id,
            config_entry=mqtt_entry,
        )
    return device.id
