"""Preset select, animation switch and apply_preset against a mocked broker."""

import json
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
    mock_restore_cache,
)

from custom_components.hue_gradient_presets import const
from custom_components.hue_gradient_presets.const import CONF_DEVICE, CONF_LINEARIZE, DOMAIN

from .common import IEEE, add_z2m_device

LIGHT = "light.tree"
TOPIC = "zigbee2mqtt/Tree/set"
STOP_EFFECT = {"state": "ON", "effect": "stop_hue_effect"}
CANDY_CANE = ["#FF0000", "#FFFFFF", "#FF0000", "#FFFFFF"]


@pytest.fixture(autouse=True)
def no_delays(monkeypatch):
    # No bridge answers here, so the topic falls back to zigbee2mqtt/<device name>;
    # test_z2m covers the lookup itself.
    monkeypatch.setattr(const, "BRIGHTNESS_DELAY", 0)
    monkeypatch.setattr(const, "TOPIC_TIMEOUT", 0)


@pytest.fixture(autouse=True)
async def unload_all(hass: HomeAssistant):
    # Unloading cancels our animation timer. The mocked MQTT client's misc loop
    # only stops on its next run, so step time once; the harness's
    # lingering-timer check then still catches anything we leak.
    yield
    for entry in hass.config_entries.async_entries():
        if entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()


async def setup(hass: HomeAssistant, mqtt_mock, light_state="off", linearize=True):
    device_id = add_z2m_device(hass)
    hass.states.async_set(LIGHT, light_state)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        data={CONF_DEVICE: device_id},
        options={CONF_LINEARIZE: linearize},
        unique_id=IEEE,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    select = registry.async_get_entity_id("select", DOMAIN, f"{entry.entry_id}_preset")
    switch = registry.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_animation")
    return select, switch


def published(mqtt_mock) -> list[dict]:
    payloads = []
    for call in mqtt_mock.async_publish.call_args_list:
        assert call.args[0] == TOPIC
        payloads.append(json.loads(call.args[1]))
    mqtt_mock.async_publish.reset_mock()
    return payloads


async def tick(hass: HomeAssistant, ticks: int = 1) -> None:
    for _ in range(ticks):
        async_fire_time_changed(hass, dt_util.utcnow() + const.ANIMATION_INTERVAL)
        await hass.async_block_till_done()


async def select(hass: HomeAssistant, entity_id: str, option: str) -> None:
    await hass.services.async_call(
        "select", "select_option", {"entity_id": entity_id, "option": option}, blocking=True
    )


async def test_preset_is_sent_in_the_order_the_light_needs(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock)
    await select(hass, preset, "Candy Cane")
    assert published(mqtt_mock) == [
        STOP_EFFECT,
        {"state": "ON", "brightness": 254, "gradient": CANDY_CANE, "gradient_style": "linear"},
        {"brightness": 254},
    ]


async def test_plain_srgb_when_linearize_is_off(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock, linearize=False)
    await select(hass, preset, "Candy Cane")
    gradient = published(mqtt_mock)[1]["gradient"]
    assert gradient == ["#D50000", "#FFFFFF", "#D50000", "#FFFFFF"]


async def test_animates_while_on_and_stops_when_light_goes_off(
    hass: HomeAssistant, mqtt_mock
) -> None:
    preset, _ = await setup(hass, mqtt_mock)
    await select(hass, preset, "Candy Cane")
    hass.states.async_set(LIGHT, "on")
    await hass.async_block_till_done()
    published(mqtt_mock)

    await tick(hass)
    assert published(mqtt_mock) == [
        {"gradient": CANDY_CANE[1:] + CANDY_CANE[:1], "gradient_style": "linear", "transition": 3}
    ]
    assert hass.states.get(preset).state == "Candy Cane"

    hass.states.async_set(LIGHT, "off")
    await hass.async_block_till_done()
    await tick(hass, 3)
    assert published(mqtt_mock) == []
    assert hass.states.get(preset).state == "Off"
    assert hass.states.get(preset).attributes["last_preset"] == "Candy Cane"


async def test_turning_light_back_on_resumes_without_resending(
    hass: HomeAssistant, mqtt_mock
) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await select(hass, preset, "Silent Night")
    hass.states.async_set(LIGHT, "off")
    await hass.async_block_till_done()
    published(mqtt_mock)

    hass.states.async_set(LIGHT, "on")
    await hass.async_block_till_done()
    assert published(mqtt_mock) == []
    assert hass.states.get(preset).state == "Silent Night"
    await tick(hass)
    assert published(mqtt_mock) == [{"brightness": 30, "transition": 3.5}]


async def test_animation_switch_stops_and_restarts(hass: HomeAssistant, mqtt_mock) -> None:
    preset, switch = await setup(hass, mqtt_mock, light_state="on")
    assert hass.states.get(switch).state == "on"
    await select(hass, preset, "Warm Gold Elegance")
    published(mqtt_mock)

    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)
    await tick(hass, 3)
    assert published(mqtt_mock) == []

    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    await tick(hass)
    assert published(mqtt_mock) == [{"brightness": 127, "transition": 3.5}]


async def test_off_option_turns_the_light_off(hass: HomeAssistant, mqtt_mock) -> None:
    turn_off = async_mock_service(hass, "light", "turn_off")
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await select(hass, preset, "Off")
    assert [c.data["entity_id"] for c in turn_off] == [LIGHT]
    assert published(mqtt_mock) == []


async def test_apply_preset_overrides(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await hass.services.async_call(
        DOMAIN,
        "apply_preset",
        {"entity_id": preset, "preset": "Candy Cane", "brightness": 100, "animation": "breathe"},
        blocking=True,
    )
    assert published(mqtt_mock)[-1] == {"brightness": 100}
    await tick(hass)
    assert published(mqtt_mock) == [{"brightness": 50, "transition": 3.5}]


async def test_restart_resumes_animation_and_switch_state(hass: HomeAssistant, mqtt_mock) -> None:
    mock_restore_cache(
        hass,
        [
            State("select.tree_preset", "Grinch Mode", {"last_preset": "Grinch Mode"}),
            State("switch.tree_animation", "on"),
        ],
    )
    preset, switch = await setup(hass, mqtt_mock, light_state="on")
    assert (preset, switch) == ("select.tree_preset", "switch.tree_animation")
    assert hass.states.get(preset).state == "Grinch Mode"
    assert published(mqtt_mock) == []
    await tick(hass)
    assert published(mqtt_mock)[0]["gradient_style"] == "mirrored"


async def test_restored_switch_off_stays_off(hass: HomeAssistant, mqtt_mock) -> None:
    mock_restore_cache(
        hass,
        [
            State("select.tree_preset", "Grinch Mode", {"last_preset": "Grinch Mode"}),
            State("switch.tree_animation", "off"),
        ],
    )
    _, switch = await setup(hass, mqtt_mock, light_state="on")
    assert hass.states.get(switch).state == "off"
    await tick(hass, 2)
    assert published(mqtt_mock) == []


async def test_entities_join_the_lights_device(hass: HomeAssistant, mqtt_mock) -> None:
    preset, switch = await setup(hass, mqtt_mock)
    registry = er.async_get(hass)
    device_id = registry.async_get(LIGHT).device_id
    assert registry.async_get(preset).device_id == device_id
    assert registry.async_get(switch).device_id == device_id


async def test_removed_device_fails_setup(hass: HomeAssistant, mqtt_mock) -> None:
    entry = MockConfigEntry(domain=DOMAIN, version=2, data={CONF_DEVICE: "gone"}, unique_id=IEEE)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_entries_from_0_1_0_must_be_re_added(hass: HomeAssistant, mqtt_mock) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, version=1, data={"light": LIGHT, "topic": "zigbee2mqtt/Tree"}
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR
