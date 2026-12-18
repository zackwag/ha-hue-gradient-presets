"""Hue's own frames, against what a Festavia took and reported back."""

import pytest

from custom_components.hue_gradient_presets.philips import effect_command, gradient_command
from custom_components.hue_gradient_presets.presets import DEFAULT_PRESETS, linearize


def frame(*args, build=gradient_command, **kwargs) -> bytes:
    command = build(*args, **kwargs)["command"]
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


def test_effect_matches_the_frame_a_festavia_played() -> None:
    # 0x00AB is on, brightness, color, effect and effect speed; 0x0C is Glisten at 0.8.
    played = bytes.fromhex("ab0001806689ad6c0ccc")
    sent = frame("glisten", "#FFB300", 128, 0.8, gamma=True, build=effect_command)
    # Bytes 4 to 7 are the color, which that frame had clipped to the light's gamut.
    assert (sent[:4], sent[8:], len(sent)) == (played[:4], played[8:], len(played))


@pytest.mark.parametrize(("color", "reported"), REPORTED.items())
def test_effect_and_gradient_colors_agree(color: str, reported: str) -> None:
    sent = frame("glisten", color, 254, 0.5, gamma=False, build=effect_command)
    x, y = (int.from_bytes(sent[i : i + 2], "little") / 0xFFFF for i in (4, 6))
    gradient_x, gradient_y = _xy(bytes.fromhex(reported))
    assert x == pytest.approx(gradient_x * 0.7347 / 4095, abs=0.0002)
    assert y == pytest.approx(gradient_y * 0.8264 / 4095, abs=0.0002)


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
