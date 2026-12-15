"""Finding a Zigbee2MQTT device's light, gradient support and topic."""

import asyncio
import json

from homeassistant.components import mqtt
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from . import const

IDENTIFIER_PREFIX = "zigbee2mqtt_"


def ieee_address(device: dr.DeviceEntry) -> str | None:
    """The device's IEEE address, if Zigbee2MQTT made it."""
    for domain, identifier in device.identifiers:
        if domain == "mqtt" and identifier.startswith(IDENTIFIER_PREFIX):
            return identifier.removeprefix(IDENTIFIER_PREFIX)
    return None


def light_entity(hass: HomeAssistant, device_id: str) -> str | None:
    for entry in er.async_entries_for_device(er.async_get(hass), device_id):
        if entry.domain == "light":
            return entry.entity_id
    return None


def has_gradient(hass: HomeAssistant, device_id: str, ieee: str) -> bool:
    # Zigbee2MQTT only exposes a gradient entity on lights that take gradients.
    return any(
        entry.unique_id.startswith(f"{ieee}_gradient_")
        for entry in er.async_entries_for_device(er.async_get(hass), device_id)
    )


async def async_resolve_topic(hass: HomeAssistant, ieee: str, fallback_name: str) -> str:
    """The device's topic, from the retained `<base topic>/bridge/devices` list.

    Falls back to `zigbee2mqtt/<fallback_name>` when no bridge answers, such as
    a base topic with a `/` in it, which the `+` wildcard doesn't reach.
    """
    found: asyncio.Future[str] = hass.loop.create_future()

    @callback
    def on_devices(msg: mqtt.ReceiveMessage) -> None:
        if found.done():
            return
        try:
            devices = json.loads(msg.payload)
        except ValueError:
            return
        for device in devices if isinstance(devices, list) else []:
            if isinstance(device, dict) and device.get("ieee_address") == ieee:
                base = msg.topic.removesuffix("/bridge/devices")
                found.set_result(f"{base}/{device['friendly_name']}")
                return

    unsubscribe = await mqtt.async_subscribe(hass, "+/bridge/devices", on_devices)
    try:
        async with asyncio.timeout(const.TOPIC_TIMEOUT):
            return await found
    except TimeoutError:
        return f"zigbee2mqtt/{fallback_name}"
    finally:
        unsubscribe()
