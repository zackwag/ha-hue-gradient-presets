"""Preset select: choosing an option paints the light with that preset."""

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import HueGradientConfigEntry
from .const import ATTR_LAST_PRESET, DOMAIN, OFF_OPTION
from .controller import GradientController
from .philips import EFFECTS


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
        self._attr_device_info = entry.runtime_data.device_info

    @property
    def options(self) -> list[str]:
        return [*self._controller.names.values(), OFF_OPTION]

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
        elif (preset_id := self._controller.preset_id_for(option)) is not None:
            await self._controller.async_apply(preset_id)

    async def async_apply_preset(
        self,
        preset: str,
        brightness: int | None = None,
        animation: str | None = None,
        speed: int | None = None,
    ) -> None:
        if (preset_id := self._controller.preset_id_for(preset)) is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_preset",
                translation_placeholders={"preset": preset},
            )
        if animation in EFFECTS and len(self._controller.presets[preset_id].colors) > 1:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="effect_needs_one_color",
                translation_placeholders={"preset": preset},
            )
        await self._controller.async_apply(preset_id, brightness, animation, speed)
