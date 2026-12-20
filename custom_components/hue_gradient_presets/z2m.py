"""Finding a Zigbee2MQTT device's light, gradient support, topic and converters version."""

import asyncio
import json
import re
from collections.abc import Callable
from typing import Any

from homeassistant.components import mqtt
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from . import const

IDENTIFIER_PREFIX = "zigbee2mqtt_"
# Koenkk/zigbee-herdsman-converters#14165: gradients get sRGB gamma from this release on.
GAMMA_FIXED_CONVERTERS = (26, 143, 0)


def ieee_address(device: dr.DeviceEntry) -> str | None:
    """The device's IEEE address, if Zigbee2MQTT made it."""
    for domain, identifier in device.identifiers:
        if domain == "mqtt" and identifier.startswith(IDENTIFIER_PREFIX):
            return identifier.removeprefix(IDENTIFIER_PREFIX)
    return None


def device_identifier(ieee: str) -> tuple[str, str]:
    """The identifier Zigbee2MQTT gives the device in Home Assistant."""
    return ("mqtt", f"{IDENTIFIER_PREFIX}{ieee}")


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


async def _async_first_retained[T](
    hass: HomeAssistant, topic_filter: str, pick: Callable[[str, Any], T | None]
) -> T | None:
    """The first non-None `pick(topic, json)` among retained messages, or None on timeout."""
    found: asyncio.Future[T] = hass.loop.create_future()

    @callback
    def on_message(msg: mqtt.ReceiveMessage) -> None:
        if found.done():
            return
        try:
            payload = json.loads(msg.payload)
        except ValueError:
            return
        if (result := pick(msg.topic, payload)) is not None:
            found.set_result(result)

    unsubscribe = await mqtt.async_subscribe(hass, topic_filter, on_message)
    try:
        async with asyncio.timeout(const.TOPIC_TIMEOUT):
            return await found
    except TimeoutError:
        return None
    finally:
        unsubscribe()


async def async_resolve_topic(
    hass: HomeAssistant, ieee: str, fallback_name: str
) -> tuple[str, str | None]:
    """The device's topic and its bridge's base topic, from the retained `<base>/bridge/devices`.

    Falls back to `zigbee2mqtt/<fallback_name>` and no base when no bridge answers,
    such as a base topic with a `/` in it, which the `+` wildcard doesn't reach.
    """

    def pick(topic: str, devices: Any) -> tuple[str, str] | None:
        for device in devices if isinstance(devices, list) else []:
            if isinstance(device, dict) and device.get("ieee_address") == ieee:
                base = topic.removesuffix("/bridge/devices")
                return f"{base}/{device['friendly_name']}", base
        return None

    found = await _async_first_retained(hass, "+/bridge/devices", pick)
    if found is None:
        return f"zigbee2mqtt/{fallback_name}", None
    return found


async def async_converters_version(hass: HomeAssistant, base: str) -> str | None:
    """The zigbee-herdsman-converters version the bridge reports in `<base>/bridge/info`."""

    def pick(_topic: str, info: Any) -> str | None:
        if not isinstance(info, dict):
            return None
        converters = info.get("zigbee_herdsman_converters")
        if isinstance(converters, dict) and isinstance(converters.get("version"), str):
            return converters["version"]
        return None

    return await _async_first_retained(hass, f"{base}/bridge/info", pick)


def applies_gradient_gamma(converters_version: str | None) -> bool:
    """Whether these converters gamma-correct gradients themselves; unknown counts as no."""
    if converters_version is None:
        return False
    parts = re.match(r"(\d+)\.(\d+)\.(\d+)", converters_version)
    if parts is None:
        return False
    return tuple(int(p) for p in parts.groups()) >= GAMMA_FIXED_CONVERTERS
