"""Preset select: choosing an option paints the light with that preset."""

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import HueGradientConfigEntry
from .const import ATTR_LAST_PRESET, OFF_OPTION
from .controller import GradientController
from .presets import PRESETS


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HueGradientConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([PresetSelect(entry)])


class PresetSelect(RestoreEntity, SelectEntity):
    """Shows the preset on the light, or Off while the light is off."""

    _attr_has_entity_name = True
    _attr_translation_key = "preset"

    def __init__(self, entry: HueGradientConfigEntry) -> None:
        self._controller: GradientController = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_preset"
        self._attr_options = [*PRESETS, OFF_OPTION]
        self.device_entry = async_entity_id_to_device(
            entry.runtime_data.hass, entry.runtime_data.light_entity_id
        )

    @property
    def current_option(self) -> str | None:
        if not self._controller.light_on:
            return OFF_OPTION
        return self._controller.preset

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {ATTR_LAST_PRESET: self._controller.preset}

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._controller.async_add_listener(self.async_write_ha_state))
        if (last := await self.async_get_last_state()) is not None:
            self._controller.async_restore(last.attributes.get(ATTR_LAST_PRESET))

    async def async_select_option(self, option: str) -> None:
        if option == OFF_OPTION:
            await self._controller.async_turn_off()
        else:
            await self._controller.async_apply(option)

    async def async_apply_preset(
        self, preset: str, brightness: int | None = None, animation: str | None = None
    ) -> None:
        await self._controller.async_apply(preset, brightness, animation)
