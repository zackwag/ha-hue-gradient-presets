# Hue Gradient Presets

A Home Assistant integration that paints Philips Hue gradient lights (Festavia, Play gradient lightstrip, Gradient Signe) with multi-color presets through Zigbee2MQTT, and keeps them gently moving.

Home Assistant's light entity has no gradient field, so this sends Zigbee2MQTT's `gradient` command directly and animates by re-sending it. Single-color presets can also play Hue's own effects, such as Glisten and Candle.

It was worked out on a Festavia. The other gradient lights take the same Zigbee2MQTT command but haven't been tried.

## What you get

For each light you add, a device of the same name with three entities. It shows up under **Linked devices** on the light's Zigbee2MQTT device page, and the light shows up under **Linked devices** on its page, so either leads to the other:

- **Preset** (`select`): pick a preset to apply it, or **Off** to turn the light off. It shows **Off** while the light is off and returns to the last preset when the light comes back on, wherever it was turned on from.
- **Animation** (`switch`): on by default, and remembers being turned off. While on, the current preset moves:
  - **Slide** moves the colors along the light, half a color at a time. Scattered presets swap whole colors instead.
  - **Twinkle** flashes one random color to white, then another as the first fades back. Scattered presets of up to 4 colors flash only some of that color's bulbs.
  - **Breathe** pulses between full and half brightness.
  - **Candle, Fireplace, Prism, Sparkle, Opal, Glisten, Underwater, Cosmos, Sunbeam** and **Enchant** are Hue's own effects, played by the light itself.
- **Restore stock presets** (`button`, under Configuration): adds back any stock preset whose name isn't in use.

And one action, `hue_gradient_presets.apply_preset`, for automations that want to override a preset's brightness, animation or animation speed:

```yaml
action: hue_gradient_presets.apply_preset
target:
  entity_id: select.christmas_tree_preset
data:
  preset: Silent Night
  brightness: 40
  animation: none
  speed: 8 # 1 (turtle) to 10 (hare)
```

## Presets

Each light starts with these presets. Only the first eight have been tried on a real light so far:

| Preset | Style | Animation |
| --- | --- | --- |
| Classic Glow | scattered | twinkle |
| Candy Cane | linear | slide |
| Old-Fashioned Multicolor | scattered | twinkle |
| Warm Gold Elegance | scattered | breathe |
| Winter Frost | scattered | twinkle |
| Grinch Mode | mirrored | slide |
| Evergreen & Gold | scattered | slide |
| Silent Night | scattered | breathe (brightness 60) |
| Spooky Halloween | scattered | twinkle |
| Fourth of July | linear | slide |
| Sweetheart | scattered | breathe |
| Shamrock | scattered | twinkle |
| Festival of Lights | scattered | twinkle |
| Autumn Harvest | linear | breathe |
| Sunset | linear | slide |
| Northern Lights | mirrored | slide |
| Ocean | linear | slide |
| New Year's Eve | scattered | twinkle |
| Warm White, Cool White, Red, Green, Blue, Purple, Gold | solid | none |

They're yours to change. On the integration's entry under **Settings > Devices & services > Hue Gradient Presets**:

- **Add preset** creates a new one.
- Each preset's edit button changes its name, colors, style, animation, animation speed or brightness.
- Each preset's menu deletes it.
- The **Restore stock presets** button, under Configuration on the integration's device page for the light, adds back any stock preset whose name isn't in use. Presets you've edited or added are left alone.

A preset has 1 to 9 colors, painted along the light in order:

- **Linear** runs them end to end.
- **Scattered** mixes them along the string.
- **Mirrored** runs them out from the middle.

**Hue effects** only work on presets with one color, because the light drops a gradient when an effect starts. They need no messages once started, and the light resumes them by itself when it's turned back on. Turning the **Animation** switch off shows the preset's plain color. Not every light supports every effect.

**Animation speed** is a slider from 1 🐢 to 10 🐇. Level 1 steps about every 12 seconds, 5 (the default, used by every stock preset) every 4 seconds, and 10 every second, with each notch the same jump in feel. Each step's fade takes a fixed share of the time between steps, so faster presets fade faster rather than jumping. The top levels send a lot of Zigbee traffic, so try 7 or 8 before going higher. On a Hue effect, the slider sets the effect's own speed instead, from slowest to fastest.

Changes show up straight away. Editing the preset that's on the light repaints it, renaming it keeps it selected, and deleting it stops its animation.

## Installation

1. In HACS, add `https://github.com/zackwag/ha-hue-gradient-presets` as a custom repository of type **Integration**, then install **Hue Gradient Presets**.
1. Restart Home Assistant.
1. Go to **Settings > Devices & services > Add integration > Hue Gradient Presets** and pick the light's device. Only Zigbee2MQTT lights that take gradients can be added.

It needs Home Assistant 2026.9 or later. The light has to come from Zigbee2MQTT, and Home Assistant's MQTT integration has to be set up. ZHA and the Hue integration don't expose gradients.

## Configuration

- **Topic**: there's nothing to set. Each time it starts, the integration finds the device by its IEEE address in Zigbee2MQTT's retained `<base topic>/bridge/devices` list, so a custom base topic, a second Zigbee2MQTT instance and renaming the device in Zigbee2MQTT all work. After a rename, reload the integration or restart Home Assistant. If no bridge answers within 5 seconds, for example because the base topic contains a `/`, it falls back to `zigbee2mqtt/<device name>`.
- **Correct gradient colors**: before zigbee-herdsman-converters 26.143.0 ([Koenkk/zigbee-herdsman-converters#14165](https://github.com/Koenkk/zigbee-herdsman-converters/pull/14165)), Zigbee2MQTT skipped sRGB gamma for gradients ([Koenkk/zigbee2mqtt#33969](https://github.com/Koenkk/zigbee2mqtt/issues/33969)), so plain colors came out pastel. **Automatic** (the default) reads the converters version from the bridge's retained `bridge/info` at startup and corrects colors only on older releases, or when the version can't be read. **Always** and **Never** override it.

## How a preset is sent

The light needs a specific order, worked out on a real Festavia:

1. Stop any Hue effect, which would otherwise hide the gradient.
1. Send the gradient. This resets brightness to full.
1. About a second later, send the preset's brightness.

Slide on a linear or mirrored preset needs an offset that Zigbee2MQTT's `gradient` command doesn't pass on, so those steps go out as a raw Hue command through Zigbee2MQTT's `command`.

A Hue effect goes out as one raw command with its color, brightness and speed. Zigbee2MQTT sends an effect and its color as two commands, and the second ends the effect.

Animation steps go out at the preset's animation speed (every 4 seconds at the default level) with a transition, so changes fade rather than jump.
