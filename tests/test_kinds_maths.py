"""The mathematics kinds: `waves`, `distribution`, `vertices`, `contour`, `array`,
`transform`, `mesh` and `walk`.

What is promised: every picture is worked out from what the document says, so a sum is
the sum of its parts, an area is the probability it stands for, a route is the shortest
one, a descent goes down and a matrix's three steps multiply back into it. What cannot
be drawn, or is not true, is refused where it is written.
"""

from __future__ import annotations

import copy
import json
import math
import re
import sys
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from fontTools.ttLib import TTFont

from drawspec import render
from drawspec.charts import _format_value
from drawspec.errors import FitError
from drawspec.examples import EXAMPLES
from drawspec.kinds.contour import Surface, descend
from drawspec.kinds.distribution import density, support
from drawspec.kinds.mesh import elements, steps
from drawspec.kinds.walk import expected, paths
from drawspec.kinds.waves import height_at
from drawspec.linear import svd, times, transposed
from drawspec.schema import Document, parse_document, validate_document
from drawspec.schema._maths import VertexEdge
from drawspec.schema.kind_array import ARRAY_REFUSED
from drawspec.schema.kind_contour import CONTOUR_REFUSED
from drawspec.schema.kind_distribution import DISTRIBUTION_REFUSED
from drawspec.schema.kind_mesh import MESH_REFUSED
from drawspec.schema.kind_transform import TRANSFORM_REFUSED
from drawspec.schema.kind_vertices import VERTICES_REFUSED, shortest_route
from drawspec.schema.kind_walk import WALK_REFUSED
from drawspec.schema.kind_waves import WAVES_REFUSED

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))

from arrows import short_arrows
from collisions import collisions

KINDS = ("waves", "distribution", "vertices", "contour", "array", "transform", "mesh", "walk")
FOLDER = Path(__file__).parents[1] / "docs/reference"
REFERENCES = sorted(path for kind in KINDS for path in FOLDER.glob(f"{kind}-*.json"))
REFUSED: dict[str, Any] = {
    "waves": WAVES_REFUSED,
    "distribution": DISTRIBUTION_REFUSED,
    "vertices": VERTICES_REFUSED,
    "contour": CONTOUR_REFUSED,
    "array": ARRAY_REFUSED,
    "transform": TRANSFORM_REFUSED,
    "mesh": MESH_REFUSED,
    "walk": WALK_REFUSED,
}


def doc(kind: str, **fields: Any) -> dict[str, Any]:
    """The kind's own example with `fields` over it; a field given as None is left out."""
    made = copy.deepcopy(dict(EXAMPLES[kind])) | fields
    return {name: value for name, value in made.items() if value is not None}


def parsed(kind: str, **fields: Any) -> Document:
    document = doc(kind, **fields)
    assert not validate_document(document)
    return parse_document(document)


# ---------------------------------------------------------------- every kind


@pytest.mark.parametrize("path", REFERENCES, ids=lambda path: path.stem)
def test_a_reference_is_drawn_clean(path: Path) -> None:
    svg = render(json.loads(path.read_text()))
    assert collisions(svg) == []
    assert short_arrows(svg) == []


@pytest.mark.parametrize("kind", KINDS)
def test_the_kinds_have_three_references_and_a_minimal_example(kind: str) -> None:
    assert sum(path.stem.startswith(f"{kind}-") for path in REFERENCES) >= 3
    assert render(doc(kind)).startswith("<svg")


@pytest.mark.parametrize(
    ("kind", "field"), [(kind, field) for kind in KINDS for field in REFUSED[kind]]
)
def test_a_field_of_another_kind_is_refused_with_the_way_out(kind: str, field: str) -> None:
    found = [v for v in validate_document(doc(kind, **{field: 1})) if v.pointer == f"/{field}"]
    assert found and REFUSED[kind][field] in found[0].message


@pytest.mark.parametrize("path", REFERENCES, ids=lambda path: path.stem)
def test_every_piece_can_be_told_apart(path: Path) -> None:
    """Something that reveals a drawing piece by piece needs a name to mean one piece."""
    svg = render(json.loads(path.read_text()), items=True)
    assert len(set(re.findall(r'data-ds-item="([^"]*)"', svg))) >= 2
    named: dict[str, str] = {}
    for tag in re.findall(r"<[^>]*data-ds-item=[^>]*>", svg):
        key = re.findall(r'data-ds-item="([^"]*)"', tag)[0]
        for name in re.findall(r'data-id="([^"]*)"', tag):
            assert named.setdefault(name, key) == key


# ---------------------------------------------------------------- refusals


REFUSALS: list[tuple[str, dict[str, Any], str]] = [
    ("waves", {"waves": [{"shape": "sine", "at": 0.2}]}, "/waves/0/at"),
    ("waves", {"waves": [{"cycles": 90}]}, "/waves/0/cycles"),
    ("waves", {"waves": [{"shape": "sum", "cycles": 2}, {}]}, "/waves/0/cycles"),
    ("waves", {"waves": [{"shape": "sum"}]}, "/waves/0/shape"),
    ("waves", {"waves": [{"shape": "sum", "of": ["b"]}, {"id": "a"}]}, "/waves/0/of/0"),
    ("waves", {"waves": [{}, {}], "relation": "adds"}, "/relation"),
    ("distribution", {"curves": [{"mean": 1}]}, "/curves/0/sd"),
    ("distribution", {"curves": [{"mean": 1, "sd": 1, "a": 2}]}, "/curves/0/a"),
    ("distribution", {"curves": [{"shape": "beta", "a": 0.5, "b": 2}]}, "/curves/0/a"),
    ("distribution", {"curves": [{"shape": "exponential", "mean": 0}]}, "/curves/0/mean"),
    ("distribution", {"curves": [{"shape": "uniform", "from": 2, "to": 1}]}, "/curves/0/to"),
    ("distribution", {"regions": [{"from": 1}]}, "/regions/0/of"),
    ("distribution", {"axis": {"min": 3, "max": 1}}, "/axis/max"),
    ("distribution", {"marks": [{"id": "x", "at": 3}, {"id": "x", "at": 4}]}, "/marks/1/id"),
    ("vertices", {"edges": [{"from": "a", "to": "z"}]}, "/edges/0/to"),
    ("vertices", {"edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}]}, "/edges/1"),
    ("vertices", {"edges": [{"from": "a", "to": "b"}]}, "/shortest"),
    ("vertices", {"edges": [{"from": "a", "to": "c", "weight": -1}]}, "/edges/0/weight"),
    ("contour", {"surface": "saddle", "minimum": "best"}, "/minimum"),
    ("contour", {"surface": "saddle", "tilt": 10}, "/tilt"),
    ("contour", {"paths": [{"from": "left", "rate": 1}]}, "/paths/0/rate"),
    ("array", {"rows": [{"cells": ["1"], "then": "next"}]}, "/rows/0/then"),
    (
        "array",
        {"rows": [{"cells": ["1"], "marks": [{"at": 1, "text": "i"}]}]},
        "/rows/0/marks/0/at",
    ),
    ("array", {"rows": [{"cells": ["1"], "marks": [{"at": 0}]}]}, "/rows/0/marks/0/text"),
    ("array", {"rows": [{"cells": ["1"] * 25}]}, "/rows/0/cells"),
    ("transform", {"matrix": [[1, 0], [0, 1], [0, 0]]}, "/matrix/2"),
    ("transform", {"matrix": [[9, 0], [0, 1]]}, "/matrix"),
    ("transform", {"style": "svd", "shape": "square"}, "/shape"),
    ("mesh", {"outline": "plate-hole", "fixed": None, "columns": 12}, "/columns"),
    ("mesh", {"outline": "plate-hole"}, "/fixed"),
    ("mesh", {"fixed": "both", "load": "tip"}, "/load"),
    ("mesh", {"high": None}, "/low"),
    ("mesh", {"load_text": "10 kN"}, "/load_text"),
    ("walk", {"model": "coin"}, "/drift"),
    ("walk", {"model": "geometric", "start": 0}, "/start"),
    ("walk", {"volatility": -1}, "/volatility"),
]


@pytest.mark.parametrize(("kind", "fields", "pointer"), REFUSALS)
def test_what_is_wrong_is_refused_where_it_is_written(
    kind: str, fields: dict[str, Any], pointer: str
) -> None:
    assert pointer in [violation.pointer for violation in validate_document(doc(kind, **fields))]


# ---------------------------------------------------------------- what is computed


def test_a_sum_is_the_sum_of_its_parts() -> None:
    content = parsed(
        "waves",
        waves=[
            {"shape": "sum", "of": ["a", "b"]},
            {"id": "a", "cycles": 2},
            {"id": "b", "cycles": 5, "amplitude": 0.4, "phase": 90},
            {"id": "c", "shape": "square"},
        ],
    ).waves
    assert content is not None
    every = content.waves
    for t in (0.0, 0.13, 0.5, 0.87):
        parts = height_at(every[1], t, every) + height_at(every[2], t, every)
        assert height_at(every[0], t, every) == pytest.approx(parts)


@pytest.mark.parametrize(
    "curve",
    [
        {"mean": 3, "sd": 0.5},
        {"shape": "exponential", "mean": 4},
        {"shape": "uniform", "from": -1, "to": 5},
        {"shape": "beta", "a": 5, "b": 2},
    ],
)
def test_the_area_under_a_density_is_one(curve: dict[str, Any]) -> None:
    content = parsed("distribution", curves=[curve]).distribution
    assert content is not None
    low, high = support(content.curves[0])
    step = (high - low) / 4000
    area = sum(density(content.curves[0], low + (i + 0.5) * step) for i in range(4000)) * step
    assert area == pytest.approx(1, abs=0.02)


def test_the_route_is_the_lightest_and_not_the_one_with_fewest_edges() -> None:
    content = parsed("vertices").vertices
    assert content is not None
    assert shortest_route(list(content.edges), False, "a", "c") == (0, 1)
    assert shortest_route(list(content.edges), True, "c", "a") == ()


def test_a_chain_leaves_every_state_with_probability_one() -> None:
    chain = {
        "vertices": [{"id": "a"}, {"id": "b"}],
        "edges": [
            {"from": "a", "to": "b", "weight": 0.4},
            {"from": "a", "to": "a", "weight": 0.6},
            {"from": "b", "to": "a", "weight": 1},
        ],
        "shortest": None,
        "chain": True,
    }
    assert not validate_document(doc("vertices", **chain))
    chain["edges"][1]["weight"] = 0.5  # type: ignore[index]
    (found,) = validate_document(doc("vertices", **chain))
    assert found.pointer == "/vertices/0" and "0.9" in found.message


@pytest.mark.parametrize("surface", ["bowl", "two-basins"])
@pytest.mark.parametrize("side", ["left", "lower left", "upper right", "right"])
def test_a_descent_goes_down(surface: str, side: str) -> None:
    content = parsed(
        "contour", surface=surface, paths=[{"from": side, "rate": 0.3, "steps": 30}]
    ).contour
    assert content is not None
    ground = Surface(content)
    heights = [ground.height(*point) for point in descend(ground, content.paths[0])]
    assert len(heights) > 2
    assert all(after < before for before, after in pairwise(heights))


@pytest.mark.parametrize(
    "matrix",
    [
        ((1.6, 0.7), (0.3, 1.0)),
        ((0.0, -1.0), (1.0, 0.0)),
        ((1.0, 0.0), (0.0, -1.0)),
        ((1.0, 2.0), (2.0, 4.0)),
        ((1.0, 0.0), (0.0, 1.0)),
    ],
)
def test_the_three_steps_multiply_back_into_the_matrix(
    matrix: tuple[tuple[float, float], tuple[float, float]],
) -> None:
    found = svd(matrix)
    large, small = found.stretch
    assert large >= small >= 0
    back = times(times(found.u, ((large, 0.0), (0.0, small))), transposed(found.v))
    for row, wanted in zip(back, matrix, strict=True):
        assert row == pytest.approx(wanted, abs=1e-9)
    assert found.v[0][0] * found.v[1][1] - found.v[0][1] * found.v[1][0] == pytest.approx(1)


@pytest.mark.parametrize("shape", ["triangles", "quads"])
def test_the_elements_fill_the_plate_and_leave_the_hole(shape: str) -> None:
    def area(points: tuple[tuple[float, float], ...]) -> float:
        turns = zip(points, (*points[1:], points[0]), strict=True)
        return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in turns)) / 2

    content = parsed("mesh", outline="plate-hole", fixed=None, columns=32, elements=shape).mesh
    assert content is not None
    cells = elements(content)
    assert len(cells) == 32 * content.rows * (2 if shape == "triangles" else 1)
    hole = 4 - sum(area(points) for _, points, _ in cells)
    assert 0 < hole < 1


def test_a_walk_is_the_same_every_time_and_another_with_another_seed() -> None:
    first, again, other = (parsed("walk", seed=seed).walk for seed in (3, 3, 4))
    assert first is not None and again is not None and other is not None
    assert paths(first) == paths(again) != paths(other)
    assert render(doc("walk", seed=3)) == render(doc("walk", seed=3))


def test_a_coin_walks_one_up_or_down_and_its_spread_is_the_root_of_the_steps() -> None:
    walk = parsed("walk", model="coin", drift=None, steps=64).walk
    assert walk is not None
    assert all(abs(b - a) == 1 for level in paths(walk) for a, b in pairwise(level))
    assert expected(walk, 1.0) == (walk.start, walk.start - 8, walk.start + 8)


def test_a_geometric_walk_never_reaches_zero() -> None:
    walk = parsed("walk", model="geometric", volatility=2, drift=-5, start=1).walk
    assert walk is not None
    assert min(map(min, paths(walk))) > 0
    assert math.isclose(expected(walk, 1.0)[0], math.exp(-5))


@pytest.mark.parametrize(
    ("value", "step", "text"),
    [(2.5, 2.5, "2.5"), (0.25, 0.25, "0.25"), (5, 5, "5"), (0.2, 0.2, "0.2"), (-0.0, 0.25, "0")],
)
def test_a_tick_shows_every_decimal_of_its_step(value: float, step: float, text: str) -> None:
    """A step of 2.5 used to print 2.5 as "2"."""
    assert _format_value(value, step) == text


def test_the_key_of_the_groups_stands_clear_of_a_loop_under_the_graph() -> None:
    graph = {
        "vertices": [{"id": "a", "group": "One"}, {"id": "b", "group": "Two"}],
        "edges": [{"from": "a", "to": "b"}, {"from": "a", "to": "a"}, {"from": "b", "to": "b"}],
        "shortest": None,
    }
    for directed in (False, True):
        assert collisions(render(doc("vertices", **graph, directed=directed))) == []


@pytest.mark.parametrize("name", ["sans", "sans-bold", "serif", "mono"])
def test_the_bundled_fonts_have_the_marks_a_formula_needs(name: str) -> None:
    """Without them a name like v\u2081 is measured by whatever font the machine has."""
    fonts = Path(__file__).parents[1] / "src/drawspec/fonts"
    known = TTFont(fonts / f"{name}.ttf").getBestCmap()
    assert {ord(mark) for mark in "\u2081\u2082\u1d40\u00b2\u03a3"} <= set(known)


def test_every_arrow_has_a_head_with_an_area() -> None:
    """Rain's arrow from the sun ended on a run of no length: its head was a dot."""
    for path in REFERENCES:
        for shape in re.findall(
            r'<polygon[^>]* points="([^"]*)"', render(json.loads(path.read_text()))
        ):
            assert len(set(re.findall(r"[-\d.]+[ ,][-\d.]+", shape))) >= 3, path.stem


def test_equal_routes_are_settled_by_the_edges_written_first() -> None:
    def links(*edges: tuple[str, str, float]) -> list[VertexEdge]:
        return [VertexEdge(*edge) for edge in edges]

    equal = links(("s", "z", 1), ("s", "a", 1), ("z", "g", 1), ("a", "g", 1))
    assert shortest_route(equal, True, "s", "g") == (0, 2)
    tiny = links(("s", "g", 3e-12), ("s", "a", 1e-12), ("a", "g", 1.5e-12))
    assert shortest_route(tiny, True, "s", "g") == (1, 2)
    rounded = links(("s", "a", 0.1), ("a", "g", 0.2), ("s", "g", 0.3))
    assert shortest_route(rounded, True, "s", "g") == (0, 1)


def test_two_thirds_of_a_geometric_walks_paths_end_in_its_band() -> None:
    walk = parsed("walk", model="geometric", volatility=0.8, drift=0.3, steps=20).walk
    assert walk is not None
    ends = [level[-1] for s in range(300) for level in paths(replace(walk, seed=s))]
    _, low, high = expected(walk, 1.0)
    assert sum(low <= end <= high for end in ends) / len(ends) == pytest.approx(0.68, abs=0.06)


@pytest.mark.parametrize("start", [1e-12, 1e9])
def test_a_walk_of_any_size_keeps_its_shape(start: float) -> None:
    svg = render(doc("walk", model="geometric", start=start, drift=1, volatility=0, mean=None))
    assert len(set(re.findall(r" L [\d.]+ ([\d.]+)", svg))) > 50


@pytest.mark.parametrize("kind", ["walk", "contour"])
def test_an_upright_name_too_long_for_its_axis_is_refused(kind: str) -> None:
    with pytest.raises(FitError, match="its axis"):
        render(doc(kind, vertical="the long name of an axis " * 8))


def test_cells_are_as_tall_as_their_words() -> None:
    svg = render(doc("array", rows=[{"cells": ["a\n\nb\n\nc", "d"]}]))
    assert min(float(h) for h in re.findall(r'<rect[^>]* height="([\d.]+)"', svg)) > 50


def test_marks_that_only_fill_take_no_room() -> None:
    done = {"at": 0, "role": "done"}
    render(doc("array", rows=[{"cells": ["1"], "marks": [done] * 6}]))


def test_a_mark_keeps_its_number_when_another_is_off_the_axis() -> None:
    fields = {"axis": {"min": 2, "max": 9}, "marks": [{"at": 40}, {"at": 5}]}
    svg = render(doc("distribution", **fields), items=True)
    assert 'data-ds-item="mark:1"' in svg and 'data-ds-item="mark:0"' not in svg


def test_a_mesh_shades_small_amounts_and_names_one_end_of_its_key() -> None:
    assert steps([0, 1e-12], 5) == [0, 4]
    assert steps([3, 3], 5) == [2, 2]
    assert "Only this" in render(doc("mesh", low="", high="Only this"))
