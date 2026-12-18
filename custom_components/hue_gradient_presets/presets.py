"""Preset data, the built-in defaults, and the color and animation math, free of Home Assistant."""

import random
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

SLIDE = "slide"
TWINKLE = "twinkle"
BREATHE = "breathe"
NONE = "none"
ANIMATIONS = [SLIDE, TWINKLE, BREATHE, NONE]
STYLES = ["linear", "scattered", "mirrored"]

# Zigbee2MQTT rejects gradients of more than 9 colors.
MAX_COLORS = 9
_HEX = re.compile(r"#[0-9A-F]{6}")

WHITE = "#FFFFFF"

# Seconds between animation steps. Each step's transition takes a fixed share of
# it, so a faster preset fades faster rather than jumping.
DEFAULT_INTERVAL = 4.0
MIN_INTERVAL = 1.0
MAX_INTERVAL = 60.0


@dataclass(frozen=True)
class Preset:
    """A gradient, how it is laid out on the string, and how it moves."""

    colors: tuple[str, ...]
    style: str
    animation: str
    brightness: int = 254
    interval: float = DEFAULT_INTERVAL


# Seeded as each light's preset subentries when it is added.
DEFAULT_PRESETS: dict[str, Preset] = {
    "Classic Glow": Preset(("#C8102E", "#00843D", "#FFF4E0"), "scattered", TWINKLE),
    "Candy Cane": Preset(("#D50000", WHITE, "#D50000", WHITE), "linear", SLIDE),
    "Old-Fashioned Multicolor": Preset(
        ("#E53935", "#FFB300", "#1E88E5", "#43A047", "#FB8C00"), "scattered", TWINKLE
    ),
    "Warm Gold Elegance": Preset(("#FFB347", "#FFD27F", "#FFF1D0"), "scattered", BREATHE),
    "Winter Frost": Preset(("#E3F2FD", "#90CAF9", WHITE, "#4FC3F7"), "scattered", TWINKLE),
    "Grinch Mode": Preset(("#76FF03", "#1B5E20", "#D50000"), "mirrored", SLIDE),
    "Evergreen & Gold": Preset(("#0B6623", "#FFD700", "#0B6623"), "scattered", SLIDE),
    "Silent Night": Preset(("#1A237E", "#3949AB", WHITE), "scattered", BREATHE, 60),
    "Spooky Halloween": Preset(("#FF6D00", "#7B1FA2", "#76FF03"), "scattered", TWINKLE),
    "Fourth of July": Preset(("#D50000", WHITE, "#1565C0"), "linear", SLIDE),
    "Sweetheart": Preset(("#D50000", "#FFB6C1", "#E040FB"), "scattered", BREATHE),
    "Shamrock": Preset(("#00C853", "#CCFF90", "#FFD600"), "scattered", TWINKLE),
    "Festival of Lights": Preset(("#1565C0", WHITE, "#FFC400"), "scattered", TWINKLE),
    "Autumn Harvest": Preset(("#D84315", "#FF8F00", "#FFC400"), "linear", BREATHE),
    "Sunset": Preset(("#FF1744", "#FF6D00", "#FFC400", "#7C4DFF"), "linear", SLIDE),
    "Northern Lights": Preset(("#00E676", "#1DE9B6", "#2979FF", "#D500F9"), "mirrored", SLIDE),
    "Ocean": Preset(("#0D47A1", "#0288D1", "#26C6DA", "#E0F7FA"), "linear", SLIDE),
    "New Year's Eve": Preset(("#FFD700", WHITE, "#FFB300"), "scattered", TWINKLE),
    # Solid colors last: the select can't group options, so they stay together at the end.
    "Warm White": Preset(("#FFE7C2",), "linear", NONE),
    "Cool White": Preset((WHITE,), "linear", NONE),
    "Red": Preset(("#D50000",), "linear", NONE),
    "Green": Preset(("#00C853",), "linear", NONE),
    "Blue": Preset(("#1565C0",), "linear", NONE),
    "Purple": Preset(("#7B1FA2",), "linear", NONE),
    "Gold": Preset(("#FFB300",), "linear", NONE),
}


def preset_from_data(data: Mapping[str, Any]) -> Preset:
    # Presets saved before animation speed existed have no interval.
    return Preset(
        tuple(data["colors"]),
        data["style"],
        data["animation"],
        int(data["brightness"]),
        float(data.get("interval", DEFAULT_INTERVAL)),
    )


def preset_to_data(preset: Preset) -> dict[str, Any]:
    return {
        "colors": list(preset.colors),
        "style": preset.style,
        "animation": preset.animation,
        "brightness": preset.brightness,
        "interval": preset.interval,
    }


def normalize_colors(colors: list[str]) -> list[str] | None:
    """Upper-case hex colors, or None unless there are 1 to MAX_COLORS valid ones."""
    normalized = [c.strip().upper() for c in colors]
    if not 1 <= len(normalized) <= MAX_COLORS:
        return None
    if not all(_HEX.fullmatch(c) for c in normalized):
        return None
    return normalized


def _srgb_to_linear(channel: float) -> float:
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def linearize(color: str) -> str:
    """Remove sRGB gamma from a hex color, keeping its brightest channel at 255.

    Zigbee2MQTT turns gradient hex into xy without gamma correction
    (Koenkk/zigbee2mqtt#33969), so plain sRGB comes out pastel. Only the
    chromaticity survives that conversion, so the rescale costs nothing.
    """
    channels = [_srgb_to_linear(int(color[i : i + 2], 16) / 255) for i in (1, 3, 5)]
    peak = max(channels)
    if peak == 0:
        return "#000000"
    return "#" + "".join(f"{round(c / peak * 255):02X}" for c in channels)


def animation_frame(
    animation: str,
    colors: list[str],
    style: str,
    brightness: int,
    step: int,
    pick: Callable[[int], int] = random.randrange,
    interval: float = DEFAULT_INTERVAL,
) -> dict | None:
    """Payload for animation step `step` (counting from 1), or None if it doesn't animate.

    Transitions were tuned on a Festavia at a 4 second interval and scale with it.
    """

    def transition(at_default: float) -> float:
        return round(at_default * interval / DEFAULT_INTERVAL, 1)

    if animation == BREATHE:
        level = brightness if step % 2 == 0 else max(1, brightness // 2)
        return {"brightness": level, "transition": transition(3.5)}
    if animation == TWINKLE:
        # Color order is invisible in the scattered style, so flash one bulb color to white.
        frame = list(colors)
        if step % 2:
            frame[pick(len(frame))] = WHITE
        return {"gradient": frame, "gradient_style": style, "transition": transition(1.5)}
    if animation == SLIDE:
        shift = step % len(colors)
        return {
            "gradient": colors[shift:] + colors[:shift],
            "gradient_style": style,
            "transition": transition(3),
        }
    return None
