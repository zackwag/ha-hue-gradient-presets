"""Config and options flows."""

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hue_gradient_presets.const import CONF_COLOR_CORRECTION, CONF_DEVICE, DOMAIN
from custom_components.hue_gradient_presets.presets import DEFAULT_PRESETS

from .common import IEEE, add_z2m_device


@pytest.fixture(autouse=True)
def skip_setup():
    with patch("custom_components.hue_gradient_presets.async_setup_entry", return_value=True):
        yield


async def submit(hass: HomeAssistant, device_id: str, correction: str = "auto"):
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    return await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_DEVICE: device_id, CONF_COLOR_CORRECTION: correction}
    )


async def test_gradient_light_is_added_by_ieee(hass: HomeAssistant) -> None:
    device_id = add_z2m_device(hass, name="Christmas Tree")
    result = await submit(hass, device_id, correction="off")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Christmas Tree"
    assert result["data"] == {CONF_DEVICE: device_id}
    assert result["options"] == {CONF_COLOR_CORRECTION: "off"}
    assert result["result"].unique_id == IEEE
    presets = [s.title for s in result["result"].subentries.values()]
    assert presets == list(DEFAULT_PRESETS)


@pytest.mark.parametrize(
    ("device", "error"),
    [
        ({"identifier_prefix": "zha_"}, "not_zigbee2mqtt"),
        ({"light": False}, "no_light"),
        ({"gradient": False}, "no_gradient"),
    ],
)
async def test_rejects_devices_it_cannot_drive(
    hass: HomeAssistant, device: dict, error: str
) -> None:
    result = await submit(hass, add_z2m_device(hass, **device))
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_DEVICE: error}


async def test_same_light_only_once(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=IEEE).add_to_hass(hass)
    result = await submit(hass, add_z2m_device(hass))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_set_correction_to_never(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data={CONF_DEVICE: "x"}, options={CONF_COLOR_CORRECTION: "auto"}
    )
    entry.add_to_hass(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_COLOR_CORRECTION: "off"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_COLOR_CORRECTION: "off"}
