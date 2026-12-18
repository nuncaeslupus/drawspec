"""The sketch look's drawing maths: reproducible, bounded, and stroke-shaped."""

from __future__ import annotations

import math

import pytest

from drawspec import sketch
from drawspec.sketch import (
    dot_scribble,
    ink_outline,
    max_displacement,
    path_data,
    repass,
    rng,
    rough_loop,
    rough_stroke,
    strokes,
)

BOX = [(0.0, 0.0), (120.0, 0.0), (120.0, 60.0), (0.0, 60.0)]


def _distance_to_segment(p: sketch.Point, a: sketch.Point, b: sketch.Point) -> float:
    ax, ay = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / (ax * ax + ay * ay)))
    return math.dist(p, (a[0] + ax * t, a[1] + ay * t))


def test_rough_line_same_seed_identical() -> None:
    line = [(0.0, 0.0), (200.0, 0.0)]
    first = rough_stroke(line, 0.6, rng(7, "line"))
    second = rough_stroke(line, 0.6, rng(7, "line"))
    assert first == second
    assert rough_stroke(line, 0.6, rng(8, "line")) != first
    assert path_data(first) == path_data(second)


def test_rng_depends_on_seed_and_primitive_only() -> None:
    assert rng(1, "a", 2.5).random() == rng(1, "a", 2.5).random()
    assert rng(1, "a").random() != rng(1, "b").random()


@pytest.mark.parametrize("roughness", [0.6, 1.0, 2.0])
def test_max_displacement_units_within_gate(roughness: float) -> None:
    """Gate `max_displacement_units <= 4.5`: no rough line strays further than that."""
    assert max_displacement(2.0) <= 4.5
    worst = 0.0
    for seed in range(40):
        for run in strokes(BOX, closed=True):
            drawn = rough_stroke(run, roughness, rng(seed, tuple(run)))
            worst = max(worst, *(_distance_to_segment(p, run[0], run[-1]) for p in drawn))
    assert worst <= max_displacement(roughness) + 1e-9


def test_zero_roughness_is_the_exact_line() -> None:
    drawn = rough_stroke([(0.0, 0.0), (90.0, 0.0)], 0, rng(1))
    assert all(y == 0 for _, y in drawn)
    assert drawn[0] == (0.0, 0.0) and drawn[-1] == (90.0, 0.0)


def test_box_splits_into_four_strokes_and_route_stays_one() -> None:
    assert len(strokes(BOX, closed=True)) == 4
    route = [(0.0, 0.0), (50.0, 0.0), (50.0, 80.0), (100.0, 80.0)]
    assert len(strokes(route, closed=False, split=False)) == 1


def test_arc_segments_merge_into_one_stroke() -> None:
    """A pie sector: radius, a rim of short segments, radius. The rim is one stroke."""
    rim = [
        (50 * math.cos(a / 20 * math.pi / 2), 50 * math.sin(a / 20 * math.pi / 2))
        for a in range(21)
    ]
    sector = [(0.0, 0.0), *rim]
    runs = strokes(sector, closed=True)
    assert len(runs) == 3
    assert max(len(run) for run in runs) == 21


def test_repass_short_stroke_none() -> None:
    short = [(0.0, 0.0), (30.0, 0.0)]
    assert all(repass(short, 1.5, 1.0, 40, rng(seed)) is None for seed in range(50))


def test_repass_happens_at_its_chance_on_long_strokes() -> None:
    long = rough_stroke([(0.0, 0.0), (200.0, 0.0)], 0.6, rng(0))
    drawn = [repass(long, 1.5, 0.8, 40, rng(seed)) for seed in range(400)]
    share = sum(r is not None for r in drawn) / len(drawn)
    assert 0.7 < share < 0.9
    assert all(repass(long, 1.5, 0.0, 40, rng(seed)) is None for seed in range(50))


def test_repass_covers_part_and_drifts_within_bounds() -> None:
    line = [(float(x), 0.0) for x in range(0, 201, 5)]
    for seed in range(200):
        thin = repass(line, 1.5, 1.0, 40, rng(seed))
        assert thin is not None
        span = thin[-1][0] - thin[0][0]
        assert 0.35 * 200 - 1e-6 <= span <= 0.7 * 200 + 1e-6
        assert max(abs(y) for _, y in thin) <= sketch.REPASS_WIDE + 1e-9
        bold = repass(line, 3.0, 1.0, 40, rng(seed))
        assert bold is not None
        assert max(abs(y) for _, y in bold) <= 3.0 / 2 + 1e-9


def test_loop_runs_past_its_start() -> None:
    loop = rough_loop(0, 0, 40, 20, 0.6, rng(3))
    assert len(loop) > 14
    assert all(30 < math.hypot(x, y * 2) < 50 for x, y in loop)


def test_ink_outline_is_closed_and_wider_than_nothing() -> None:
    outline = ink_outline(rough_stroke([(0.0, 0.0), (100.0, 0.0)], 0.6, rng(1)), 2, rng(2))
    assert len(outline) >= 4
    assert max(y for _, y in outline) > 0 > min(y for _, y in outline)


def test_dot_scribble_stays_inside_the_dot() -> None:
    points, pen = dot_scribble(10, 10, 6, rng(5))
    assert pen == 3
    assert all(math.dist(p, (10, 10)) + pen / 2 <= 6 * 1.1 for p in points)


def test_path_data_is_one_curve() -> None:
    data = path_data([(0, 0), (10, 2), (20, 0), (30, 1)])
    assert data.startswith("M 0 0 C") and data.count("M") == 1 and data.count("C") == 3
    assert path_data([(0, 0), (10, 0), (10, 10)], closed=True).endswith("Z")


def test_long_flat_loop_stays_within_reach() -> None:
    for seed in range(30):
        loop = rough_loop(0, 0, 200, 20, 0.6, rng(seed))
        assert max(abs(y) for _, y in loop) <= 20 + sketch.max_reach(0.6)
