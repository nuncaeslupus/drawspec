"""Sketched fills: hachure, paint and painted patterns, and every reference doc drawn."""

from __future__ import annotations

import json
import math
import re
from itertools import pairwise
from pathlib import Path

import pytest

from drawspec import render
from drawspec.emit import emit
from drawspec.scene import Rect, Scene
from drawspec.sketch import HACHURE_ANGLE, hachure, paint_amount, painted, rng
from drawspec.theme import SketchConfig, SketchStyle, load_theme

REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "reference"
TINT = "#2a6fc0"  # declared by the default theme
BOX = [(0.0, 0.0), (100.0, 0.0), (100.0, 60.0), (0.0, 60.0)]


def _boundary_distance(point: tuple[float, float]) -> float:
    x, y = point
    inside = 0 <= x <= 100 and 0 <= y <= 60
    if inside:
        return min(x, 100 - x, y, 60 - y)
    return math.hypot(max(0.0, -x, x - 100), max(0.0, -y, y - 60))


def _drawn(rect: Rect, fill: str = "hachure") -> str:
    scene = Scene(width=200, height=200, primitives=(rect,))
    config = SketchConfig(SketchStyle(on=True, repass=0, fill=fill), seed=0)
    return emit(scene, load_theme(), sketch=config)


def _hachure_strokes(svg: str) -> int:
    return len(re.findall(r'<path [^>]*fill="none" [^>]*stroke-width="1"', svg))


def test_small_shape_not_hatched() -> None:
    small = _drawn(
        Rect(role="step", x=10, y=10, width=12, height=12, fill="solid", fill_colour=TINT)
    )
    big = _drawn(
        Rect(role="step", x=10, y=10, width=120, height=80, fill="solid", fill_colour=TINT)
    )
    assert _hachure_strokes(small) == 0
    assert _hachure_strokes(big) > 10


def test_paint_fill_is_one_coat() -> None:
    svg = _drawn(
        Rect(role="step", x=10, y=10, width=120, height=80, fill="solid", fill_colour=TINT), "paint"
    )
    assert _hachure_strokes(svg) == 0
    assert len(re.findall(r'stroke="none"', svg)) == 1


def test_paint_edge_within_amount() -> None:
    amount = paint_amount(100, 60)
    assert amount <= 4.5
    for seed in range(20):
        edge = painted(BOX, amount, rng(seed))
        distances = [_boundary_distance(p) for p in edge]
        assert max(distances) <= amount + 1e-6
        outside = sum(not (0 <= x <= 100 and 0 <= y <= 60) for x, y in edge)
        assert 0.15 < outside / len(edge) < 0.85  # it spills about as often as it misses


def test_paint_fades_at_a_sharp_corner() -> None:
    sliver = [(0.0, 0.0), (120.0, -8.0), (120.0, 8.0)]
    for seed in range(10):
        edge = painted(sliver, 4.0, rng(seed))
        tip = min(edge, key=lambda p: math.dist(p, (0.0, 0.0)))
        assert math.dist(tip, (0.0, 0.0)) < 0.5


def test_hachure_runs_against_the_hatch_pattern() -> None:
    """The greyscale invariant: hachure and the `hatch` pattern differ in direction."""
    assert HACHURE_ANGLE > 0  # down to the right; `hatch` is `M 0 5 L 5 0`, up to the right
    lines = hachure(BOX, 5, 0, rng(1))
    assert lines
    for line in lines:
        (x0, y0), (x1, y1) = line[0], line[-1]
        assert (y1 - y0) * (x1 - x0) > 0


def test_hachure_stays_near_its_shape() -> None:
    for line in hachure(BOX, 5, 0.6, rng(2)):
        assert all(_boundary_distance(p) < 4 or (0 < p[0] < 100 and 0 < p[1] < 60) for p in line)


@pytest.mark.parametrize("path", sorted(REFERENCE.glob("*.json")), ids=lambda p: p.stem)
def test_reference_docs_render_with_sketch(path: Path) -> None:
    """Gate `reference_docs_rendering_with_sketch == all`."""
    document = json.loads(path.read_text(encoding="utf-8"))
    svg = render({**document, "sketch": {"seed": 0}})
    assert 'data-ds-seed="0"' in svg


def test_hachure_keeps_one_stroke_when_the_gap_is_wider_than_the_shape() -> None:
    assert len(hachure(BOX, 500, 0, rng(1))) == 1


def test_painted_edge_is_resampled_evenly() -> None:
    edge = painted(BOX, 0.0001, rng(1))
    steps = [math.dist(a, b) for a, b in pairwise(edge)]
    assert max(steps) <= 2.5 + 0.01


def test_paint_reach_is_inside_the_inset() -> None:
    from drawspec.sketch import PAINT_MAX, max_reach

    assert max_reach(0) >= PAINT_MAX
