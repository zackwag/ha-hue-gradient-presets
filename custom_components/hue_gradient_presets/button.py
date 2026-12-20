"""Restore button: adds back stock presets that were deleted, leaving the others alone."""

from types import MappingProxyType

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HueGradientConfigEntry
from .const import SUBENTRY_PRESET
from .presets import DEFAULT_PRESETS, preset_to_data


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HueGradientConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([RestorePresetsButton(entry)])


class RestorePresetsButton(ButtonEntity):
    """Re-adds each stock preset whose name no preset uses; edited ones are kept."""

    _attr_has_entity_name = True
    _attr_translation_key = "restore_presets"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry: HueGradientConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_restore_presets"
        self._attr_device_info = entry.runtime_data.device_info

    async def async_press(self) -> None:
        taken = {
            s.title.casefold()
            for s in self._entry.subentries.values()
            if s.subentry_type == SUBENTRY_PRESET
        }
        for name, preset in DEFAULT_PRESETS.items():
            if name.casefold() in taken:
                continue
            self.hass.config_entries.async_add_subentry(
                self._entry,
                ConfigSubentry(
                    data=MappingProxyType(preset_to_data(preset)),
                    subentry_type=SUBENTRY_PRESET,
                    title=name,
                    unique_id=None,
                ),
            )
