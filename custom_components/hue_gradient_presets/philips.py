"""Hue's own gradient frame, for what Zigbee2MQTT's `gradient` key leaves out.

Zigbee2MQTT always sends gradients at offset 0, and a Festavia ignores an offset
that arrives without its colors, so a partial shift needs the whole frame. The
format is documented at
https://github.com/chrivers/bifrost/blob/master/doc/hue-zigbee-format.md
"""

_FADE_SPEED = 0x0010
_GRADIENT_PARAMS = 0x0040
_GRADIENT_COLORS = 0x0100
_STYLES = {"linear": 0x00, "scattered": 0x02, "mirrored": 0x04}
_MAX_X = 0.7347
_MAX_Y = 0.8264


def srgb_to_linear(channel: float) -> float:
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def _encode_color(color: str, gamma: bool) -> bytes:
    """A hex color as 12-bit x and y, with the same math as Zigbee2MQTT so hues match."""
    red, green, blue = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    if gamma:
        red, green, blue = (srgb_to_linear(c) for c in (red, green, blue))
    # Zigbee2MQTT's wide-gamut D65 matrix.
    x = red * 0.664511 + green * 0.154324 + blue * 0.162028
    y = red * 0.283881 + green * 0.668433 + blue * 0.047685
    z = red * 0.000088 + green * 0.07231 + blue * 0.986039
    total = x + y + z or 1
    scaled_x = round(x / total * 4095 / _MAX_X)
    scaled_y = round(y / total * 4095 / _MAX_Y)
    return bytes([scaled_x & 0xFF, (scaled_y & 0xF) << 4 | scaled_x >> 8, scaled_y >> 4])


def gradient_command(
    colors: list[str], style: str, offset: float, transition: float, gamma: bool
) -> dict:
    """Zigbee2MQTT payload for a gradient shifted by `offset` colors, in eighths.

    `gamma` is whether to gamma-correct, as the bridge's own `gradient` key would.
    """
    # Zigbee2MQTT reverses gradients, so reverse here too or the colors would flip.
    encoded = b"".join(_encode_color(c, gamma) for c in reversed(colors))
    frame = (
        (_FADE_SPEED | _GRADIENT_PARAMS | _GRADIENT_COLORS).to_bytes(2, "little")
        + round(transition * 10).to_bytes(2, "little")
        + bytes([4 + len(encoded), len(colors) << 4, _STYLES[style], 0, 0])
        + encoded
        + bytes([len(colors) << 3, round(offset * 8)])
    )
    return {
        "command": {
            "cluster": "manuSpecificPhilips2",
            "command": "multiColor",
            "payload": {"data": list(frame)},
        }
    }
