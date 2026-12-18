"""Config flow: pick a Zigbee2MQTT gradient light's device; subentry flow: its presets."""

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryData,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.selector import (
    DeviceSelector,
    DeviceSelectorConfig,
    EntityFilterSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from . import z2m
from .const import (
    CONF_ANIMATION,
    CONF_BRIGHTNESS,
    CONF_COLOR_CORRECTION,
    CONF_COLORS,
    CONF_DEVICE,
    CONF_NAME,
    CONF_SPEED,
    CONF_STYLE,
    CORRECTION_AUTO,
    CORRECTION_MODES,
    DOMAIN,
    OFF_OPTION,
    SUBENTRY_PRESET,
)
from .philips import EFFECTS
from .presets import (
    ANIMATIONS,
    DEFAULT_PRESETS,
    DEFAULT_SPEED,
    MAX_SPEED,
    MIN_SPEED,
    STYLES,
    TWINKLE,
    normalize_colors,
    preset_to_data,
)

CORRECTION_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_COLOR_CORRECTION, default=CORRECTION_AUTO): SelectSelector(
            SelectSelectorConfig(
                options=CORRECTION_MODES,
                translation_key="color_correction",
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
    }
)

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_DEVICE): DeviceSelector(
            DeviceSelectorConfig(
                integration="mqtt", entity=EntityFilterSelectorConfig(domain="light")
            )
        ),
    }
).extend(CORRECTION_SCHEMA.schema)

PRESET_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME): TextSelector(),
        vol.Required(CONF_COLORS): TextSelector(
            TextSelectorConfig(type=TextSelectorType.COLOR, multiple=True)
        ),
        vol.Required(CONF_STYLE): SelectSelector(
            SelectSelectorConfig(
                options=STYLES, translation_key="style", mode=SelectSelectorMode.DROPDOWN
            )
        ),
        vol.Required(CONF_ANIMATION): SelectSelector(
            SelectSelectorConfig(
                options=ANIMATIONS, translation_key="animation", mode=SelectSelectorMode.DROPDOWN
            )
        ),
        vol.Required(CONF_BRIGHTNESS): NumberSelector(
            NumberSelectorConfig(min=1, max=254, mode=NumberSelectorMode.SLIDER)
        ),
        vol.Required(CONF_SPEED, default=DEFAULT_SPEED): NumberSelector(
            NumberSelectorConfig(
                min=MIN_SPEED, max=MAX_SPEED, step=1, mode=NumberSelectorMode.SLIDER
            )
        ),
    }
)

NEW_PRESET = {
    CONF_COLORS: ["#FF0000", "#00FF00"],
    CONF_STYLE: "scattered",
    CONF_ANIMATION: TWINKLE,
    CONF_BRIGHTNESS: 254,
    CONF_SPEED: DEFAULT_SPEED,
}


def default_subentries() -> list[ConfigSubentryData]:
    return [
        ConfigSubentryData(
            subentry_type=SUBENTRY_PRESET,
            title=name,
            data=preset_to_data(preset),
            unique_id=None,
        )
        for name, preset in DEFAULT_PRESETS.items()
    ]


class HueGradientPresetsConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            device = dr.async_get(self.hass).async_get(user_input[CONF_DEVICE])
            ieee = z2m.ieee_address(device) if device else None
            if device is None or ieee is None:
                errors[CONF_DEVICE] = "not_zigbee2mqtt"
            elif z2m.light_entity(self.hass, device.id) is None:
                errors[CONF_DEVICE] = "no_light"
            elif not z2m.has_gradient(self.hass, device.id, ieee):
                errors[CONF_DEVICE] = "no_gradient"
            else:
                await self.async_set_unique_id(ieee)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=device.name_by_user or device.name or ieee,
                    data={CONF_DEVICE: device.id},
                    options={CONF_COLOR_CORRECTION: user_input[CONF_COLOR_CORRECTION]},
                    subentries=default_subentries(),
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "OptionsFlowHandler":
        return OptionsFlowHandler()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_PRESET: PresetSubentryFlow}


class OptionsFlowHandler(OptionsFlow):
    # Not OptionsFlowWithReload: the entry's update listener applies option changes live.
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                CORRECTION_SCHEMA, self.config_entry.options
            ),
        )


class PresetSubentryFlow(ConfigSubentryFlow):
    """Adds or edits one preset."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._async_step_preset("user", user_input, None)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        return await self._async_step_preset(
            "reconfigure", user_input, self._get_reconfigure_subentry()
        )

    async def _async_step_preset(
        self, step_id: str, user_input: dict[str, Any] | None, subentry: ConfigSubentry | None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            colors = normalize_colors(user_input[CONF_COLORS])
            if not name or name.casefold() in self._taken_names(subentry):
                errors[CONF_NAME] = "name_taken"
            elif colors is None:
                errors[CONF_COLORS] = "invalid_colors"
            elif user_input[CONF_ANIMATION] in EFFECTS and len(colors) > 1:
                errors[CONF_ANIMATION] = "effect_needs_one_color"
            else:
                data = {
                    CONF_COLORS: colors,
                    CONF_STYLE: user_input[CONF_STYLE],
                    CONF_ANIMATION: user_input[CONF_ANIMATION],
                    CONF_BRIGHTNESS: int(user_input[CONF_BRIGHTNESS]),
                    CONF_SPEED: int(user_input[CONF_SPEED]),
                }
                if subentry is None:
                    return self.async_create_entry(title=name, data=data)
                return self.async_update_and_abort(
                    self._get_entry(), subentry, title=name, data=data
                )
        if user_input is not None:
            suggested = user_input
        elif subentry is not None:
            suggested = {CONF_NAME: subentry.title, **subentry.data}
        else:
            suggested = NEW_PRESET
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(PRESET_SCHEMA, suggested),
            errors=errors,
        )

    def _taken_names(self, editing: ConfigSubentry | None) -> set[str]:
        # "Off" is the select's own option for turning the light off.
        taken = {OFF_OPTION.casefold()}
        for other in self._get_entry().subentries.values():
            if other.subentry_type != SUBENTRY_PRESET:
                continue
            if editing is None or other.subentry_id != editing.subentry_id:
                taken.add(other.title.casefold())
        return taken
