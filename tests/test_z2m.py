"""Looking up a device's topic from Zigbee2MQTT's bridge."""

import asyncio
import json
from datetime import timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    async_fire_mqtt_message,
    async_fire_time_changed,
)

from custom_components.hue_gradient_presets import const
from custom_components.hue_gradient_presets.z2m import (
    applies_gradient_gamma,
    async_converters_version,
    async_resolve_topic,
)

from .common import IEEE

DEVICES = [
    {"ieee_address": "0xcoordinator", "friendly_name": "Coordinator"},
    {"ieee_address": IEEE, "friendly_name": "Living Room/Tree"},
]


@pytest.fixture(autouse=True)
async def stop_mqtt_timer(hass: HomeAssistant):
    yield
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()


async def resolve_with(hass: HomeAssistant, messages: list[tuple[str, str]], lookup=None):
    task = hass.async_create_task(lookup or async_resolve_topic(hass, IEEE, "Tree"))
    for _ in range(5):
        await asyncio.sleep(0)
    for topic, payload in messages:
        async_fire_mqtt_message(hass, topic, payload)
    return await task


async def test_topic_comes_from_the_bridge_that_knows_the_device(
    hass: HomeAssistant, mqtt_mock
) -> None:
    topic = await resolve_with(
        hass,
        [
            ("zigbee2mqtt/bridge/devices", "not json"),
            ("zigbee2mqtt/bridge/devices", json.dumps(DEVICES[:1])),
            ("z2m_upstairs/bridge/devices", json.dumps(DEVICES)),
        ],
    )
    assert topic == ("z2m_upstairs/Living Room/Tree", "z2m_upstairs")


async def test_falls_back_to_device_name_without_a_bridge(
    hass: HomeAssistant, mqtt_mock, monkeypatch
) -> None:
    monkeypatch.setattr(const, "TOPIC_TIMEOUT", 0.01)
    assert await resolve_with(hass, []) == ("zigbee2mqtt/Tree", None)


async def test_converters_version_comes_from_bridge_info(hass: HomeAssistant, mqtt_mock) -> None:
    info = {"version": "2.14.4", "zigbee_herdsman_converters": {"version": "26.139.0"}}
    version = await resolve_with(
        hass,
        [
            ("z2m_upstairs/bridge/info", "not json"),
            ("z2m_upstairs/bridge/info", json.dumps({"version": "2.14.4"})),
            ("z2m_upstairs/bridge/info", json.dumps(info)),
        ],
        async_converters_version(hass, "z2m_upstairs"),
    )
    assert version == "26.139.0"


@pytest.mark.parametrize(
    ("version", "applies"),
    [
        ("26.143.0", True),
        ("26.143.1-dev", True),
        ("27.0.0", True),
        ("26.142.9", False),
        ("26.139.0", False),
        ("garbage", False),
        (None, False),
    ],
)
def test_applies_gradient_gamma(version: str | None, applies: bool) -> None:
    assert applies_gradient_gamma(version) is applies
