"""Applies presets to one gradient light over Zigbee2MQTT and runs its animation."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta

from homeassistant.components import mqtt
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_OFF, STATE_ON
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval

from . import const, z2m
from .philips import EFFECTS, effect_command
from .presets import MAX_COLORS, NONE, TWINKLE, Preset, animation_frame, linearize, preset_from_data


def linked_device_info(hass: HomeAssistant, light: dr.DeviceEntry, ieee: str) -> DeviceInfo:
    """This integration's own device for the light, linked to Zigbee2MQTT's.

    Home Assistant keeps each device to one integration and lists devices of other
    integrations that share an identifier as linked devices, so sharing Zigbee2MQTT's
    identifier shows each on the other's page.
    """
    area = ar.async_get(hass).async_get_area(light.area_id) if light.area_id else None
    return DeviceInfo(
        identifiers={z2m.device_identifier(ieee)},
        name=light.name_by_user or light.name,
        manufacturer=light.manufacturer,
        model=light.model,
        suggested_area=area.name if area else None,
    )


class GradientController:
    """State shared by a light's preset select and animation switch."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device: dr.DeviceEntry,
        light_entity_id: str,
        topic: str,
        bridge_corrects: bool,
    ) -> None:
        self.hass = hass
        self.device = device
        # Config entries are keyed by the light's IEEE address.
        self.device_info = linked_device_info(hass, device, entry.unique_id)
        self.light_entity_id = light_entity_id
        self._entry = entry
        self._topic = f"{topic}/set"
        self._bridge_corrects = bridge_corrects
        self._linearize = self._should_linearize()
        self.presets: dict[str, Preset] = {}
        self.names: dict[str, str] = {}
        self._load_presets()
        self.preset_id: str | None = None
        self.animate = True
        self._active: Preset | None = None
        self._repaint_when_on = False
        self._step = 0
        self._cancel_animation: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []

    @property
    def preset(self) -> str | None:
        """Name of the last preset applied, if it still exists."""
        return self.names.get(self.preset_id) if self.preset_id else None

    def preset_id_for(self, name: str) -> str | None:
        return next((pid for pid, n in self.names.items() if n == name), None)

    @property
    def light_on(self) -> bool:
        state = self.hass.states.get(self.light_entity_id)
        return state is not None and state.state == STATE_ON

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Follow the light's state; returns the unsubscribe."""
        unsub = async_track_state_change_event(
            self.hass, self.light_entity_id, self._async_light_changed
        )

        @callback
        def stop() -> None:
            unsub()
            self._stop_animation()

        return stop

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    async def async_apply(
        self,
        preset_id: str,
        brightness: int | None = None,
        animation: str | None = None,
        speed: int | None = None,
    ) -> None:
        preset = self.presets[preset_id]
        if brightness is not None:
            preset = replace(preset, brightness=brightness)
        if animation is not None:
            preset = replace(preset, animation=animation)
        if speed is not None:
            preset = replace(preset, speed=speed)
        self.preset_id = preset_id
        self._active = preset
        self._stop_animation()
        self._notify()
        await self._async_paint(preset)
        self._start_animation()

    async def _async_paint(self, preset: Preset) -> None:
        self._repaint_when_on = False
        if self.animate and preset.animation in EFFECTS:
            await self._publish(
                effect_command(
                    preset.animation,
                    self._colors(preset)[0],
                    preset.brightness,
                    preset.effect_speed,
                    self._bridge_corrects,
                )
            )
            return
        # A running Hue effect paints the string one color and hides the gradient.
        # Brightness goes here too, or a light that was off comes on at its old level.
        await self._publish(
            {"state": "ON", "brightness": preset.brightness, "effect": "stop_hue_effect"}
        )
        await self._publish(
            {
                "state": "ON",
                "brightness": preset.brightness,
                "gradient": self._colors(preset),
                "gradient_style": preset.style,
            }
        )

    async def async_turn_off(self) -> None:
        self._stop_animation()
        await self.hass.services.async_call(
            LIGHT_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: self.light_entity_id}, blocking=True
        )

    @callback
    def async_set_animation(self, on: bool) -> None:
        self.animate = on
        if on:
            self._start_animation()
        else:
            self._stop_animation()
        self._notify()

    async def async_switch_animation(self, on: bool) -> None:
        """Set the animation from the switch, and change what's on the light if that needs it."""
        self.async_set_animation(on)
        preset = self._active
        if preset is None:
            return
        # Twinkle always has a slot lit white, which would stay behind.
        ends_twinkle = not on and preset.animation == TWINKLE
        if preset.animation not in EFFECTS and not ends_twinkle:
            return
        if not self.light_on:
            self._repaint_when_on = True
        elif ends_twinkle:
            await self._publish(
                {
                    "gradient": self._colors(preset),
                    "gradient_style": preset.style,
                    "transition": 1.5,
                }
            )
        else:
            await self._async_paint(preset)

    @callback
    def async_restore(self, name: str | None) -> None:
        """Resume a preset restored at startup, without re-sending it to the light."""
        if name is not None and (preset_id := self.preset_id_for(name)) is not None:
            self.preset_id = preset_id
            self._start_animation()
            self._notify()

    async def async_entry_updated(self) -> None:
        """Presets or options changed: show edits on the light straight away."""
        before = self.presets.get(self.preset_id) if self.preset_id else None
        linearize_before = self._linearize
        self._linearize = self._should_linearize()
        self._load_presets()
        changed = before != self.presets.get(self.preset_id) or self._linearize != linearize_before
        if self.preset_id is not None and self.preset_id not in self.presets:
            if self.light_on and self._active and self._active.animation in EFFECTS:
                await self._publish({"effect": "stop_hue_effect"})
            self.preset_id = None
            self._active = None
            self._stop_animation()
        elif self.preset_id is not None and self.light_on and changed:
            await self.async_apply(self.preset_id)
            return
        self._notify()

    def _should_linearize(self) -> bool:
        mode = self._entry.options.get(const.CONF_COLOR_CORRECTION, const.CORRECTION_AUTO)
        if mode == const.CORRECTION_AUTO:
            return not self._bridge_corrects
        return mode == const.CORRECTION_ON

    def _load_presets(self) -> None:
        subentries = [
            s for s in self._entry.subentries.values() if s.subentry_type == const.SUBENTRY_PRESET
        ]
        self.presets = {s.subentry_id: preset_from_data(s.data) for s in subentries}
        self.names = {s.subentry_id: s.title for s in subentries}

    @callback
    def _async_light_changed(self, event: Event[EventStateChangedData]) -> None:
        # Turned on from anywhere: the light resumes its last gradient or Hue effect,
        # so only a stepped animation needs restarting. Off or unavailable: stop sending.
        if self.light_on:
            if self._cancel_animation is None:
                self._start_animation()
            if self._repaint_when_on and self._active is not None:
                self._entry.async_create_task(self.hass, self._async_paint(self._active))
        else:
            self._stop_animation()
        self._notify()

    def _colors(self, preset: Preset) -> list[str]:
        colors = [linearize(c) if self._linearize else c for c in preset.colors]
        if preset.animation == TWINKLE and preset.style == "scattered":
            # Repeating the colors keeps the mix, and each flash lights fewer bulbs.
            colors *= MAX_COLORS // len(colors)
        if len(colors) == 1:
            # A Festavia ignores a gradient of one color and keeps showing its old color.
            colors *= 2
        return colors

    @callback
    def _start_animation(self) -> None:
        self._stop_animation()
        if self._active is None and self.preset_id is not None:
            self._active = self.presets[self.preset_id]
        if not self.animate or not self.light_on or self._active is None:
            return
        if self._active.animation == NONE or self._active.animation in EFFECTS:
            return
        self._step = 0
        self._cancel_animation = async_track_time_interval(
            self.hass,
            self._async_animate,
            timedelta(seconds=self._active.interval),
            cancel_on_shutdown=True,
        )

    @callback
    def _stop_animation(self) -> None:
        if self._cancel_animation is not None:
            self._cancel_animation()
            self._cancel_animation = None

    async def _async_animate(self, _now: datetime) -> None:
        preset = self._active
        if preset is None:
            return
        self._step += 1
        frame = animation_frame(
            preset.animation,
            self._colors(preset),
            preset.style,
            preset.brightness,
            self._step,
            interval=preset.interval,
            bridge_gamma=self._bridge_corrects,
        )
        if frame is not None:
            await self._publish(frame)

    async def _publish(self, payload: dict) -> None:
        await mqtt.async_publish(self.hass, self._topic, json.dumps(payload))

    @callback
    def _notify(self) -> None:
        for update in self._listeners:
            update()
