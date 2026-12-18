"""Hue's gradient frame, against what a Festavia reported after Zigbee2MQTT's own `gradient`."""

import pytest

from custom_components.hue_gradient_presets.philips import gradient_command
from custom_components.hue_gradient_presets.presets import DEFAULT_PRESETS, linearize


def frame(*args, **kwargs) -> bytes:
    command = gradient_command(*args, **kwargs)["command"]
    assert (command["cluster"], command["command"]) == ("manuSpecificPhilips2", "multiColor")
    return bytes(command["payload"]["data"])


# As read back from a Festavia after Zigbee2MQTT (converters 26.139.0, no gamma) sent
# them. Only colors inside its gamut work here: it reports others clipped.
REPORTED = {"#FF0D0C": "187e5e", "#29FF2E": "0135b1", "#FFFFFF": "07e765"}


def test_matches_what_zigbee2mqtt_sends() -> None:
    # 0x0150 is fade speed, gradient params and colors; then a 3 second fade, the
    # length, 3 colors, the style, the colors last to first, scale 3 and offset 0.
    expected = "50011e000d30000000" + "".join(reversed(REPORTED.values())) + "1800"
    assert frame(list(REPORTED), "linear", offset=0, transition=3, gamma=False).hex() == expected


def test_offset_is_in_eighths() -> None:
    colors = ["#FF0000", "#FFFFFF", "#0000FF"]
    assert frame(colors, "linear", offset=1.5, transition=3, gamma=False)[-2:] == bytes([24, 12])


@pytest.mark.parametrize("name", list(DEFAULT_PRESETS))
def test_either_side_correcting_gives_the_same_color(name: str) -> None:
    """Colors don't jump on a bridge that gamma-corrects, nor on one that doesn't."""
    colors = list(DEFAULT_PRESETS[name].colors)
    ours = frame([linearize(c) for c in colors], "linear", 0, 3, gamma=False)
    bridge = frame(colors, "linear", 0, 3, gamma=True)
    assert len(ours) == len(bridge)
    for i in range(9, len(ours) - 2, 3):
        for a, b in zip(_xy(ours[i : i + 3]), _xy(bridge[i : i + 3]), strict=True):
            # Linearized hex is rounded to 8 bits, so allow a hair in 12-bit units.
            assert abs(a - b) <= 12


def _xy(color: bytes) -> tuple[int, int]:
    return (color[1] & 0xF) << 8 | color[0], color[2] << 4 | color[1] >> 4
