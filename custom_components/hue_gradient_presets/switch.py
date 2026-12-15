"""Animation switch: opt-out, so it starts on and remembers being turned off."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import HueGradientConfigEntry
from .controller import GradientController


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HueGradientConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AnimationSwitch(entry)])


class AnimationSwitch(RestoreEntity, SwitchEntity):
    """Animates the current preset while on."""

    _attr_has_entity_name = True
    _attr_translation_key = "animation"

    def __init__(self, entry: HueGradientConfigEntry) -> None:
        self._controller: GradientController = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_animation"
        self.device_entry = async_entity_id_to_device(
            entry.runtime_data.hass, entry.runtime_data.light_entity_id
        )

    @property
    def is_on(self) -> bool:
        return self._controller.animate

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._controller.async_add_listener(self.async_write_ha_state))
        if (last := await self.async_get_last_state()) is not None:
            self._controller.async_set_animation(last.state != STATE_OFF)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._controller.async_set_animation(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._controller.async_set_animation(False)
