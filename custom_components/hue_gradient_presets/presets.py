"""Built-in presets and the colour and animation maths, free of Home Assistant."""

import random
from collections.abc import Callable
from dataclasses import dataclass

SLIDE = "slide"
TWINKLE = "twinkle"
BREATHE = "breathe"
NONE = "none"
ANIMATIONS = [SLIDE, TWINKLE, BREATHE, NONE]

WHITE = "#FFFFFF"


@dataclass(frozen=True)
class Preset:
    """A gradient, how it is laid out on the string, and how it moves."""

    colors: tuple[str, ...]
    style: str
    animation: str
    brightness: int = 254


PRESETS: dict[str, Preset] = {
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
}


def _srgb_to_linear(channel: float) -> float:
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def linearize(color: str) -> str:
    """Remove sRGB gamma from a hex colour, keeping its brightest channel at 255.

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
) -> dict | None:
    """Payload for animation step `step` (counting from 1), or None if it doesn't animate."""
    if animation == BREATHE:
        level = brightness if step % 2 == 0 else max(1, brightness // 2)
        return {"brightness": level, "transition": 3.5}
    if animation == TWINKLE:
        # Colour order is invisible in the scattered style, so flash one bulb colour to white.
        frame = list(colors)
        if step % 2:
            frame[pick(len(frame))] = WHITE
        return {"gradient": frame, "gradient_style": style, "transition": 1.5}
    if animation == SLIDE:
        shift = step % len(colors)
        return {
            "gradient": colors[shift:] + colors[:shift],
            "gradient_style": style,
            "transition": 3,
        }
    return None
