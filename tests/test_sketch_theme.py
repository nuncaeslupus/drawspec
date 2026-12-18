"""The sketch theme and the hand faces: bundled, measured, and small."""

from __future__ import annotations

import re

import pytest

from drawspec import render
from drawspec.text.fontlib import HAND_FONTS_DIR
from drawspec.text.measure import TextMeasurer
from drawspec.theme import HAND_MONO, HAND_SANS, hand_drawn, load_theme

FLOW = {"version": 1, "kind": "flow", "nodes": [{"id": "a", "text": "Write the review"}]}


def test_sketch_theme_loads_and_measures_hand_face() -> None:
    theme = load_theme("sketch")
    assert theme.sketch.on
    assert theme.font.sans[0] == HAND_SANS and theme.font.mono[0] == HAND_MONO
    measurer = TextMeasurer(theme.font.stacks())
    for role in ("sans", "mono"):
        for weight in ("normal", "bold"):
            resolved = measurer.resolve(role, weight)
            assert resolved.path.parent == HAND_FONTS_DIR
            assert not resolved.substituted
    # A box fits the text as Shantell Sans sets it, which is wider than DejaVu's.
    svg = render({**FLOW, "theme": "sketch", "sketch": False})  # exact, to read the box
    width = float(re.search(r'width="([\d.]+)"', svg.split("<rect", 1)[1]).group(1))  # type: ignore[union-attr]
    text = measurer.measure("Write the review", "sans", theme.scale.body).width
    assert width > text
    dejavu = TextMeasurer(load_theme().font.stacks()).measure("Write the review", "sans", 13).width
    assert text != dejavu


def test_sketch_over_any_theme_swaps_faces_and_scale_only() -> None:
    blueprint = load_theme("blueprint")
    drawn = hand_drawn(blueprint)
    assert drawn.font.sans[0] == HAND_SANS
    assert drawn.scale.body == blueprint.scale.body + 2
    assert drawn.canvas == blueprint.canvas and drawn.roles == blueprint.roles
    assert hand_drawn(load_theme("sketch")) == load_theme("sketch")


def test_sketch_true_renders_in_the_hand_face() -> None:
    assert "Shantell Sans" in render({**FLOW, "sketch": {"seed": 1}})
    assert "Shantell Sans" not in render(FLOW)


def test_sketch_theme_lightens_the_mindmap_taper() -> None:
    assert load_theme("sketch").mindmap.taper == (3.5, 2.2, 1.5)


def test_wheel_size_growth_kb_within_gate() -> None:
    """Gate `wheel_size_growth_kb <= 400`: the hand faces stay small."""
    total = sum(path.stat().st_size for path in HAND_FONTS_DIR.glob("*.ttf"))
    assert len(list(HAND_FONTS_DIR.glob("*.ttf"))) == 4
    assert total / 1024 <= 400


def test_sketch_shrinks_back_to_the_themes_own_smallest_body() -> None:
    """The hand is wider and a step larger; whatever fitted before still fits."""
    default, drawn = load_theme(), hand_drawn(load_theme())
    smallest = default.scale.body * default.fit.scale_min
    assert drawn.scale.body * drawn.fit.scale_min == pytest.approx(smallest)
    sketch = load_theme("sketch")
    assert sketch.scale.body * sketch.fit.scale_min <= smallest
