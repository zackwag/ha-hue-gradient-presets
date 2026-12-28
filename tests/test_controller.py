"""Preset select, animation switch and apply_preset against a mocked broker."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
    mock_restore_cache,
)

from custom_components.hue_gradient_presets import const, z2m
from custom_components.hue_gradient_presets.config_flow import default_subentries
from custom_components.hue_gradient_presets.const import CONF_COLOR_CORRECTION, CONF_DEVICE, DOMAIN
from custom_components.hue_gradient_presets.philips import effect_command, gradient_command
from custom_components.hue_gradient_presets.presets import (
    ANIMATIONS,
    DEFAULT_INTERVAL,
    DEFAULT_PRESETS,
    linearize,
)

from .common import IEEE, add_z2m_device

LIGHT = "light.tree"
TOPIC = "zigbee2mqtt/Tree/set"
STOP_EFFECT = {"state": "ON", "brightness": 254, "effect": "stop_hue_effect"}
CANDY_CANE = ["#FF0000", "#FFFFFF", "#FF0000", "#FFFFFF"]


@pytest.fixture(autouse=True)
def no_delays(monkeypatch):
    # No bridge answers here, so the topic falls back to zigbee2mqtt/<device name>;
    # test_z2m covers the lookup itself.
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


async def setup(hass: HomeAssistant, mqtt_mock, light_state="off", correction="auto"):
    device_id = add_z2m_device(hass)  # Gets the existing device if a test added it first.
    hass.states.async_set(LIGHT, light_state)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_DEVICE: device_id},
        options={CONF_COLOR_CORRECTION: correction},
        unique_id=IEEE,
        subentries_data=default_subentries(),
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


async def tick(hass: HomeAssistant, ticks: int = 1, seconds: float = DEFAULT_INTERVAL) -> None:
    for _ in range(ticks):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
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
    ]


async def test_dim_preset_is_never_sent_brighter(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock)
    await select(hass, preset, "Silent Night")
    assert [payload["brightness"] for payload in published(mqtt_mock)] == [60, 60]


async def test_solid_color_is_sent_twice(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock)
    await select(hass, preset, "Red")
    assert published(mqtt_mock)[1]["gradient"] == ["#FF0000", "#FF0000"]


async def test_plain_srgb_when_correction_is_never(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock, correction="off")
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
        gradient_command(CANDY_CANE, "linear", offset=0.5, transition=3, gamma=False)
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
    assert published(mqtt_mock)[-1]["brightness"] == 100
    await tick(hass)
    assert published(mqtt_mock) == [{"brightness": 50, "transition": 3.5}]


async def test_apply_preset_overrides_animation_speed(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await hass.services.async_call(
        DOMAIN,
        "apply_preset",
        {"entity_id": preset, "preset": "Candy Cane", "speed": 10},
        blocking=True,
    )
    published(mqtt_mock)
    await tick(hass, seconds=1)
    assert published(mqtt_mock) == [
        gradient_command(CANDY_CANE, "linear", offset=0.5, transition=0.8, gamma=False)
    ]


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
    colors = [linearize(c) for c in DEFAULT_PRESETS["Grinch Mode"].colors]
    assert published(mqtt_mock) == [
        gradient_command(colors, "mirrored", offset=0.5, transition=3, gamma=False)
    ]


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


async def test_entities_get_a_device_linked_to_the_light(
    hass: HomeAssistant, mqtt_mock, hass_ws_client
) -> None:
    light_device_id = add_z2m_device(hass)
    area = ar.async_get(hass).async_create("Living Room")
    dr.async_get(hass).async_update_device(light_device_id, area_id=area.id)
    preset, switch = await setup(hass, mqtt_mock)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    entities = er.async_get(hass)
    devices = dr.async_get(hass)

    own = devices.async_get(entities.async_get(preset).device_id)
    assert own.id != light_device_id
    assert entities.async_get(switch).device_id == own.id
    assert own.config_entry_id == entry.entry_id
    assert own.identifiers == {("mqtt", f"zigbee2mqtt_{IEEE}")}
    assert own.name == "Tree"
    assert own.area_id == area.id
    # The light's own device is left to Zigbee2MQTT.
    assert devices.async_get(light_device_id).config_entry_id != entry.entry_id

    assert await async_setup_component(hass, "config", {})
    client = await hass_ws_client(hass)
    for device_id, linked in ((own.id, light_device_id), (light_device_id, own.id)):
        await client.send_json_auto_id(
            {"type": "config/device_registry/list_linked_devices", "device_id": device_id}
        )
        assert (await client.receive_json())["result"] == {"linked_devices": [linked]}


async def test_upgrade_moves_entities_off_the_lights_device(hass: HomeAssistant, mqtt_mock) -> None:
    # Before linked devices, the entities sat on Zigbee2MQTT's device.
    light_device_id = add_z2m_device(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_DEVICE: light_device_id},
        unique_id=IEEE,
        subentries_data=default_subentries(),
    )
    entry.add_to_hass(hass)
    entities = er.async_get(hass)
    old = entities.async_get_or_create(
        "select",
        DOMAIN,
        f"{entry.entry_id}_preset",
        config_entry=entry,
        device_id=light_device_id,
        suggested_object_id="christmas_tree_preset",
    )
    hass.states.async_set(LIGHT, "off")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    moved = entities.async_get(old.entity_id)
    assert moved.entity_id == "select.christmas_tree_preset"
    assert moved.device_id not in (None, light_device_id)


async def test_removed_device_fails_setup(hass: HomeAssistant, mqtt_mock) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_DEVICE: "gone"}, unique_id=IEEE)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR


def preset_id(hass: HomeAssistant, name: str) -> str:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    return next(s.subentry_id for s in entry.subentries.values() if s.title == name)


async def preset_flow(hass: HomeAssistant, data: dict, subentry_id: str | None = None):
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    context = {"source": "user"}
    if subentry_id is not None:
        context = {"source": "reconfigure", "subentry_id": subentry_id}
    flow = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "preset"), context=context
    )
    result = await hass.config_entries.subentries.async_configure(flow["flow_id"], data)
    await hass.async_block_till_done()
    return result


PINK = {
    "name": "Pink",
    "colors": ["#ff0000", "#ffffff"],
    "style": "linear",
    "animation": "none",
    "brightness": 200,
}


async def test_new_preset_can_be_selected(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock)
    result = await preset_flow(hass, PINK)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert hass.states.get(preset).attributes["options"][-2:] == ["Pink", "Off"]

    await select(hass, preset, "Pink")
    assert published(mqtt_mock)[1:] == [
        {
            "state": "ON",
            "brightness": 200,
            "gradient": ["#FF0000", "#FFFFFF"],
            "gradient_style": "linear",
        },
    ]


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"name": "candy cane"}, {"name": "name_taken"}),
        ({"name": " off "}, {"name": "name_taken"}),
        ({"colors": []}, {"colors": "invalid_colors"}),
        ({"colors": ["#FF0000"] * 10}, {"colors": "invalid_colors"}),
        ({"animation": "glisten"}, {"animation": "effect_needs_one_color"}),
    ],
)
async def test_preset_form_rejects(hass: HomeAssistant, mqtt_mock, change, error) -> None:
    await setup(hass, mqtt_mock)
    result = await preset_flow(hass, {**PINK, **change})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == error


async def test_editing_the_active_preset_repaints_the_light(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await select(hass, preset, "Candy Cane")
    published(mqtt_mock)

    result = await preset_flow(hass, {**PINK, "name": "Candy Cane"}, preset_id(hass, "Candy Cane"))
    assert result["type"] is FlowResultType.ABORT
    assert published(mqtt_mock)[1]["gradient"] == ["#FF0000", "#FFFFFF"]


async def test_renaming_the_active_preset_keeps_it_selected_without_resending(
    hass: HomeAssistant, mqtt_mock
) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await select(hass, preset, "Silent Night")
    published(mqtt_mock)

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    subentry = entry.subentries[preset_id(hass, "Silent Night")]
    await preset_flow(hass, {"name": "Quiet Night", **subentry.data}, subentry.subentry_id)
    assert published(mqtt_mock) == []
    assert hass.states.get(preset).state == "Quiet Night"


async def test_deleting_the_active_preset_stops_it(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await select(hass, preset, "Candy Cane")
    published(mqtt_mock)

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_remove_subentry(entry, preset_id(hass, "Candy Cane"))
    await hass.async_block_till_done()
    await tick(hass, 2)
    assert published(mqtt_mock) == []
    assert hass.states.get(preset).state == "unknown"
    assert "Candy Cane" not in hass.states.get(preset).attributes["options"]


async def test_turning_off_color_correction_repaints_the_light(
    hass: HomeAssistant, mqtt_mock
) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await select(hass, preset, "Candy Cane")
    published(mqtt_mock)

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_COLOR_CORRECTION: "off"}
    )
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert published(mqtt_mock)[1]["gradient"] == ["#D50000", "#FFFFFF", "#D50000", "#FFFFFF"]


async def test_apply_preset_rejects_unknown_names(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "apply_preset", {"entity_id": preset, "preset": "Nope"}, blocking=True
        )


async def press_restore(hass: HomeAssistant) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    button = er.async_get(hass).async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_restore_presets"
    )
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await hass.async_block_till_done()


async def test_restore_adds_back_deleted_stock_presets_only(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_remove_subentry(entry, preset_id(hass, "Candy Cane"))
    hass.config_entries.async_remove_subentry(entry, preset_id(hass, "Gold"))
    edited = entry.subentries[preset_id(hass, "Silent Night")]
    await preset_flow(hass, {**PINK, "name": "Silent Night"}, edited.subentry_id)
    await preset_flow(hass, PINK)
    await hass.async_block_till_done()

    await press_restore(hass)

    titles = [s.title for s in entry.subentries.values()]
    assert sorted(titles) == sorted([*DEFAULT_PRESETS, "Pink"])
    assert entry.subentries[edited.subentry_id].data["colors"] == ["#FF0000", "#FFFFFF"]
    assert {"Candy Cane", "Gold"} <= set(hass.states.get(preset).attributes["options"])

    await press_restore(hass)
    assert len(entry.subentries) == len(DEFAULT_PRESETS) + 1


@pytest.mark.parametrize(
    ("version", "correction", "corrected"),
    [
        ("26.139.0", "auto", True),
        ("26.143.0", "auto", False),
        (None, "auto", True),
        ("26.143.0", "on", True),
        ("26.139.0", "off", False),
    ],
)
async def test_automatic_correction_follows_the_bridge_converters(
    hass: HomeAssistant, mqtt_mock, monkeypatch, version, correction, corrected
) -> None:
    async def resolve(*_args):
        return "zigbee2mqtt/Tree", "zigbee2mqtt"

    async def converters(*_args):
        return version

    monkeypatch.setattr(z2m, "async_resolve_topic", resolve)
    monkeypatch.setattr(z2m, "async_converters_version", converters)
    preset, _ = await setup(hass, mqtt_mock, correction=correction)
    await select(hass, preset, "Candy Cane")
    gradient = published(mqtt_mock)[1]["gradient"]
    assert gradient == (CANDY_CANE if corrected else ["#D50000", "#FFFFFF", "#D50000", "#FFFFFF"])


@pytest.mark.parametrize(("version", "gamma"), [("26.139.0", False), ("26.143.0", True)])
async def test_slide_gamma_corrects_when_the_bridge_does(
    hass: HomeAssistant, mqtt_mock, monkeypatch, version, gamma
) -> None:
    """Slide encodes its own frames, so its colors must match the bridge's `gradient`."""

    async def resolve(*_args):
        return "zigbee2mqtt/Tree", "zigbee2mqtt"

    async def converters(*_args):
        return version

    monkeypatch.setattr(z2m, "async_resolve_topic", resolve)
    monkeypatch.setattr(z2m, "async_converters_version", converters)
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await select(hass, preset, "Sunset")
    sent = published(mqtt_mock)[1]["gradient"]
    await tick(hass)
    assert published(mqtt_mock) == [gradient_command(sent, "linear", 0.5, 3, gamma)]


@pytest.mark.parametrize(
    ("name", "repeats"), [("Classic Glow", 3), ("Winter Frost", 2), ("Old-Fashioned Multicolor", 1)]
)
async def test_scattered_twinkle_repeats_colors_for_smaller_flashes(
    hass: HomeAssistant, mqtt_mock, name, repeats
) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on", correction="off")
    await select(hass, preset, name)
    painted = published(mqtt_mock)[1]["gradient"]
    assert painted == list(DEFAULT_PRESETS[name].colors) * repeats

    await tick(hass, 2)
    for frame in published(mqtt_mock):
        # At most one slot changes: a preset's own white can be the one picked.
        assert sum(a != b for a, b in zip(painted, frame["gradient"], strict=True)) <= 1


async def test_switching_twinkle_off_clears_the_white_flash(hass: HomeAssistant, mqtt_mock) -> None:
    preset, switch = await setup(hass, mqtt_mock, light_state="on", correction="off")
    await select(hass, preset, "Old-Fashioned Multicolor")
    await tick(hass)
    published(mqtt_mock)

    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)
    colors = list(DEFAULT_PRESETS["Old-Fashioned Multicolor"].colors)
    assert published(mqtt_mock) == [
        {"gradient": colors, "gradient_style": "scattered", "transition": 1.5}
    ]
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    assert published(mqtt_mock) == []

    # With the light off, sending colors could turn it on, so that waits.
    await set_light(hass, "off")
    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)
    assert published(mqtt_mock) == []
    await set_light(hass, "on")
    assert published(mqtt_mock)[1]["gradient"] == colors


async def test_linear_twinkle_keeps_its_layout(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await hass.services.async_call(
        DOMAIN,
        "apply_preset",
        {"entity_id": preset, "preset": "Candy Cane", "animation": "twinkle"},
        blocking=True,
    )
    assert published(mqtt_mock)[1]["gradient"] == CANDY_CANE


GLISTEN = effect_command("glisten", linearize("#FFB300"), 200, 1.0, gamma=False)
PLAIN_GOLD = [
    STOP_EFFECT | {"brightness": 200},
    {
        "state": "ON",
        "brightness": 200,
        "gradient": [linearize("#FFB300")] * 2,
        "gradient_style": "linear",
    },
]


async def play_glisten(hass: HomeAssistant, preset: str) -> None:
    await hass.services.async_call(
        DOMAIN,
        "apply_preset",
        {
            "entity_id": preset,
            "preset": "Gold",
            "animation": "glisten",
            "brightness": 200,
            "speed": 10,
        },
        blocking=True,
    )


async def set_light(hass: HomeAssistant, state: str) -> None:
    hass.states.async_set(LIGHT, state)
    await hass.async_block_till_done()


async def test_effect_is_sent_once_and_left_to_the_light(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock)
    await play_glisten(hass, preset)
    assert published(mqtt_mock) == [GLISTEN]

    await set_light(hass, "on")
    await tick(hass, 3)
    await set_light(hass, "off")
    await set_light(hass, "on")
    await tick(hass, 3)
    assert published(mqtt_mock) == []


async def test_animation_switch_ends_and_restarts_an_effect(hass: HomeAssistant, mqtt_mock) -> None:
    preset, switch = await setup(hass, mqtt_mock, light_state="on")
    await play_glisten(hass, preset)
    published(mqtt_mock)

    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)
    assert published(mqtt_mock) == PLAIN_GOLD
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    assert published(mqtt_mock) == [GLISTEN]


async def test_switching_an_effect_off_while_dark_waits_for_the_light(
    hass: HomeAssistant, mqtt_mock
) -> None:
    preset, switch = await setup(hass, mqtt_mock, light_state="on")
    await play_glisten(hass, preset)
    await set_light(hass, "off")
    published(mqtt_mock)

    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)
    assert published(mqtt_mock) == []
    await set_light(hass, "on")
    assert published(mqtt_mock) == PLAIN_GOLD
    await set_light(hass, "off")
    await set_light(hass, "on")
    assert published(mqtt_mock) == []


async def test_deleting_a_preset_playing_an_effect_stops_it(hass: HomeAssistant, mqtt_mock) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    await play_glisten(hass, preset)
    published(mqtt_mock)

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_remove_subentry(entry, preset_id(hass, "Gold"))
    await hass.async_block_till_done()
    assert published(mqtt_mock) == [{"effect": "stop_hue_effect"}]


async def test_apply_preset_rejects_an_effect_on_several_colors(
    hass: HomeAssistant, mqtt_mock
) -> None:
    preset, _ = await setup(hass, mqtt_mock, light_state="on")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "apply_preset",
            {"entity_id": preset, "preset": "Candy Cane", "animation": "glisten"},
            blocking=True,
        )
    assert published(mqtt_mock) == []


async def test_effect_names_agree_everywhere() -> None:
    """The action's options and labels are written out by hand, so keep them in step."""
    root = Path(const.__file__).parent
    strings = json.loads((root / "strings.json").read_text())
    assert list(strings["selector"]["animation"]["options"]) == ANIMATIONS
    assert strings == json.loads((root / "translations/en.json").read_text())
    action = load_yaml_dict(str(root / "services.yaml"))["apply_preset"]
    assert action["fields"]["animation"]["selector"]["select"]["options"] == ANIMATIONS
