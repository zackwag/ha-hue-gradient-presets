"""Color and animation math."""

from itertools import pairwise

import pytest

from custom_components.hue_gradient_presets.const import OFF_OPTION
from custom_components.hue_gradient_presets.presets import (
    ANIMATIONS,
    BREATHE,
    DEFAULT_PRESETS,
    NONE,
    SLIDE,
    STYLES,
    TWINKLE,
    Preset,
    animation_frame,
    linearize,
    normalize_colors,
    preset_from_data,
    preset_to_data,
    speed_interval,
)

# What the tree showed correctly by eye before this integration: the same
# presets, linearized by hand in the original automation.
VERIFIED_ON_DEVICE = {
    "Classic Glow": ["#FF020C", "#00FF34", "#FFE7BE"],
    "Candy Cane": ["#FF0000", "#FFFFFF", "#FF0000", "#FFFFFF"],
    "Old-Fashioned Multicolor": ["#FF0D0C", "#FF7300", "#0450FF", "#29FF2E", "#FF4500"],
    "Warm Gold Elegance": ["#FF7310", "#FFA436", "#FFE0A1"],
    "Winter Frost": ["#C7E7FF", "#4B9FFF", "#FFFFFF", "#1596FF"],
    "Grinch Mode": ["#2EFF00", "#19FF21", "#FF0000"],
    "Evergreen & Gold": ["#06FF20", "#FFAD00", "#06FF20"],
    "Silent Night": ["#0D15FF", "#1A2AFF", "#FFFFFF"],
}


@pytest.mark.parametrize("name", list(VERIFIED_ON_DEVICE))
def test_linearize_matches_colors_verified_on_device(name: str) -> None:
    assert [linearize(c) for c in DEFAULT_PRESETS[name].colors] == VERIFIED_ON_DEVICE[name]


@pytest.mark.parametrize(("name", "preset"), DEFAULT_PRESETS.items())
def test_default_presets_are_valid(name: str, preset: Preset) -> None:
    assert normalize_colors(list(preset.colors)) == list(preset.colors)
    assert preset.style in STYLES
    assert preset.animation in ANIMATIONS
    assert 1 <= preset.brightness <= 254
    assert name.casefold() != OFF_OPTION.casefold()


def test_linearize_black() -> None:
    assert linearize("#000000") == "#000000"


@pytest.mark.parametrize("style", ["linear", "mirrored"])
def test_slide_moves_half_a_color_per_step_and_wraps(style: str) -> None:
    colors = ["#FF0000", "#00FF00", "#0000FF"]
    frames = [
        animation_frame(SLIDE, colors, style, 254, step)["command"]["payload"]["data"]
        for step in range(1, 8)
    ]
    assert [f[-1] / 8 for f in frames] == [0.5, 1, 1.5, 2, 2.5, 0, 0.5]
    # Only the offset changes.
    assert len({tuple(f[:-1]) for f in frames}) == 1


def test_scattered_slide_swaps_whole_colors() -> None:
    colors = ["#A", "#B", "#C"]
    assert animation_frame(SLIDE, colors, "scattered", 254, 1)["gradient"] == ["#B", "#C", "#A"]
    assert animation_frame(SLIDE, colors, "scattered", 254, 3)["gradient"] == colors


def test_twinkle_flashes_one_color_white() -> None:
    colors = ["#A", "#B", "#C"]
    assert animation_frame(TWINKLE, colors, "scattered", 254, 1) == {
        "gradient": ["#A", "#FFFFFF", "#C"],
        "gradient_style": "scattered",
        "transition": 1.5,
    }
    assert colors == ["#A", "#B", "#C"]


@pytest.mark.parametrize("count", range(2, 10))
def test_twinkle_always_moves_on_and_reaches_every_slot(count: int) -> None:
    colors = [f"#{i}" for i in range(count)]
    lit = []
    for step in range(1, 5):
        # Every slot this step could pick.
        options = range(len(range(step % 2, count, 2)))
        frames = [
            animation_frame(TWINKLE, colors, "scattered", 254, step, pick=lambda n, i=i: i)
            for i in options
        ]
        assert all(frame["gradient"].count("#FFFFFF") == 1 for frame in frames)
        lit.append({frame["gradient"].index("#FFFFFF") for frame in frames})
    assert all(not now & then for now, then in pairwise(lit))
    assert set().union(*lit) == set(range(count))


def test_twinkle_on_a_single_slot_fades_back() -> None:
    frames = [animation_frame(TWINKLE, ["#A"], "linear", 254, step) for step in (1, 2, 3)]
    assert [frame["gradient"] for frame in frames] == [["#A"], ["#FFFFFF"], ["#A"]]


def test_breathe_alternates_half_and_full_and_never_reaches_zero() -> None:
    assert animation_frame(BREATHE, [], "scattered", 60, 1) == {"brightness": 30, "transition": 3.5}
    assert animation_frame(BREATHE, [], "scattered", 60, 2)["brightness"] == 60
    assert animation_frame(BREATHE, [], "scattered", 1, 1)["brightness"] == 1


def test_transitions_scale_with_interval() -> None:
    assert animation_frame(BREATHE, [], "scattered", 60, 1, interval=8)["transition"] == 7
    assert (
        animation_frame(SLIDE, ["#A", "#B"], "scattered", 254, 1, interval=2)["transition"] == 1.5
    )
    assert animation_frame(TWINKLE, ["#A"], "linear", 254, 1, interval=1)["transition"] == 0.4


def test_speed_levels_run_from_turtle_to_hare() -> None:
    intervals = [speed_interval(speed) for speed in range(1, 11)]
    assert intervals == sorted(intervals, reverse=True)
    assert intervals[0] == pytest.approx(12.13, abs=0.01)
    assert intervals[4] == pytest.approx(4)
    assert intervals[9] == pytest.approx(1)
    # Every notch is the same jump in feel.
    ratios = [b / a for a, b in pairwise(intervals)]
    assert ratios == pytest.approx([ratios[0]] * 9)


def test_presets_saved_without_speed_use_the_default() -> None:
    data = preset_to_data(DEFAULT_PRESETS["Candy Cane"])
    del data["speed"]
    assert preset_from_data(data) == DEFAULT_PRESETS["Candy Cane"]
    assert DEFAULT_PRESETS["Candy Cane"].interval == pytest.approx(4)
    assert preset_from_data(preset_to_data(Preset(("#A",), "linear", SLIDE, 10, 8))).speed == 8


def test_effect_speed_spans_the_whole_range() -> None:
    speeds = [Preset(("#A",), "linear", "glisten", speed=level).effect_speed for level in (1, 10)]
    assert speeds == [0, 1]


def test_none_has_no_frames() -> None:
    assert animation_frame(NONE, ["#A"], "linear", 254, 1) is None


def test_normalize_colors() -> None:
    assert normalize_colors(["#ff0000", " #00ff00 "]) == ["#FF0000", "#00FF00"]
    assert normalize_colors([]) is None
    assert normalize_colors(["#FF0000"] * 10) is None
    assert normalize_colors(["red"]) is None
