"""Config and options flows."""

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hue_gradient_presets.const import (
    CONF_LIGHT,
    CONF_LINEARIZE,
    CONF_TOPIC,
    DOMAIN,
)


@pytest.fixture(autouse=True)
def skip_setup():
    with patch("custom_components.hue_gradient_presets.async_setup_entry", return_value=True):
        yield


def add_z2m_light(hass: HomeAssistant, name: str = "Christmas Tree") -> str:
    mqtt_entry = MockConfigEntry(domain="mqtt")
    mqtt_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=mqtt_entry.entry_id,
        identifiers={("mqtt", "zigbee2mqtt_0x0017880100000001")},
        name=name,
    )
    entity = er.async_get(hass).async_get_or_create(
        "light", "mqtt", "0x0017880100000001_light", device_id=device.id
    )
    hass.states.async_set(entity.entity_id, "on", {"friendly_name": name})
    return entity.entity_id


async def start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_topic_defaults_to_device_name(hass: HomeAssistant) -> None:
    light = add_z2m_light(hass)
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_LIGHT: light, CONF_LINEARIZE: True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Christmas Tree"
    assert result["data"] == {CONF_LIGHT: light, CONF_TOPIC: "zigbee2mqtt/Christmas Tree"}
    assert result["options"] == {CONF_LINEARIZE: True}


async def test_explicit_topic_wins_and_loses_trailing_slash(hass: HomeAssistant) -> None:
    light = add_z2m_light(hass)
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_LIGHT: light, CONF_TOPIC: "z2m/Tree/", CONF_LINEARIZE: False}
    )
    assert result["data"][CONF_TOPIC] == "z2m/Tree"
    assert result["options"] == {CONF_LINEARIZE: False}


async def test_topic_required_without_a_device(hass: HomeAssistant) -> None:
    hass.states.async_set("light.loose", "on")
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_LIGHT: "light.loose", CONF_LINEARIZE: True}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_TOPIC: "topic_required"}


async def test_same_light_only_once(hass: HomeAssistant) -> None:
    light = add_z2m_light(hass)
    MockConfigEntry(domain=DOMAIN, unique_id=light).add_to_hass(hass)
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_LIGHT: light, CONF_LINEARIZE: True}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_turn_off_linearize(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_LIGHT: "light.tree", CONF_TOPIC: "zigbee2mqtt/Tree"},
        options={CONF_LINEARIZE: True},
    )
    entry.add_to_hass(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_LINEARIZE: False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_LINEARIZE: False}
