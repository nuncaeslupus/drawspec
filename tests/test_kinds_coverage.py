"""`coverage` — equal circles on a lattice with a declared overlap.

The kind's promise is that the drawing cannot contradict its label, so it is
asserted on the rendered SVG: the distance between neighbouring centres is
`2r(1 - overlap)` for the circles' own radius, and cells that are not neighbours
do not intersect. The refusals are asserted by the pointer and by naming the limit.
"""

from __future__ import annotations

import json
import math
import re
from itertools import combinations
from pathlib import Path
from typing import Any

import pytest

from drawspec import render
from drawspec.schema import READABILITY_BUDGET, validate_document
from drawspec.schema.kind_coverage import coverage_lattice, coverage_limit

REFERENCE = Path(__file__).resolve().parent.parent / "docs" / "reference"
REFERENCES = sorted(REFERENCE.glob("coverage-*.json"))
ELLIPSE = re.compile(r'<ellipse cx="([\d.]+)" cy="([\d.]+)" rx="([\d.]+)" ry="[\d.]+"')


def cells(count: int) -> list[dict[str, str]]:
    return [{"id": f"c{n}", "text": f"AP {n}"} for n in range(count)]


def document(count: int = 4, **extra: Any) -> dict[str, Any]:
    found: dict[str, Any] = {
        "version": 1,
        "kind": "coverage",
        "layout": "hex",
        "overlap": 0.177,
        "cells": cells(count),
    }
    found.update(extra)
    return found


def circles(source: dict[str, Any]) -> list[tuple[float, float, float]]:
    """The cells' circles in the rendered SVG, without the small centre marks."""
    found = [(float(x), float(y), float(r)) for x, y, r in ELLIPSE.findall(render(source))]
    radius = max(r for _, _, r in found)
    return [item for item in found if item[2] == radius]


def neighbours(layout: str, count: int) -> set[tuple[int, int]]:
    centres = coverage_lattice(layout, count)
    return {
        (i, j)
        for i, j in combinations(range(count), 2)
        if math.dist(centres[i], centres[j]) < 1 + 1e-6
    }


def test_the_opos_wifi_case_renders() -> None:
    assert not validate_document(document())
    assert len(circles(document())) == 4


@pytest.mark.parametrize(
    ("layout", "count", "overlap"),
    [("hex", 4, 0.177), ("hex", 7, 0.3), ("row", 3, 0.4), ("square", 6, 0.2), ("hex", 2, 0.9)],
)
def test_the_rendered_centre_distance_is_the_declared_overlap(
    layout: str, count: int, overlap: float
) -> None:
    found = circles(document(count, layout=layout, overlap=overlap))
    near = neighbours(layout, count)
    assert near
    for i, j in near:
        distance = math.dist(found[i][:2], found[j][:2])
        assert distance == pytest.approx(2 * found[i][2] * (1 - overlap), rel=1e-3)


@pytest.mark.parametrize(
    ("layout", "count"), [("hex", 4), ("hex", 7), ("hex", 8), ("row", 4), ("square", 8)]
)
def test_cells_that_are_not_neighbours_do_not_intersect(layout: str, count: int) -> None:
    overlap = round(coverage_limit(layout, count) - 0.01, 3)
    found = circles(document(count, layout=layout, overlap=overlap))
    near = neighbours(layout, count)
    for i, j in combinations(range(count), 2):
        distance = math.dist(found[i][:2], found[j][:2])
        if (i, j) in near:
            assert distance < 2 * found[i][2]
        else:
            assert distance > 2 * found[i][2]


def test_the_limits_are_the_lattices() -> None:
    assert coverage_limit("hex", 4) == pytest.approx(1 - 1 / math.sqrt(3))
    assert coverage_limit("square", 4) == pytest.approx(1 - 1 / math.sqrt(2))
    assert coverage_limit("row", 3) == pytest.approx(0.5)
    assert coverage_limit("hex", 3) == 1.0


def test_an_overlap_past_the_limit_is_refused_naming_it() -> None:
    found = validate_document(document(overlap=0.43))
    assert [v.pointer for v in found] == ["/overlap"]
    assert "0.4226" in found[0].message
    assert "42.3 %" in found[0].message


@pytest.mark.parametrize("overlap", [0, -0.1, 1, 1.5])
def test_an_overlap_outside_zero_to_one_is_refused(overlap: float) -> None:
    pointers = [v.pointer for v in validate_document(document(overlap=overlap))]
    assert "/overlap" in pointers


def test_more_than_eight_cells_are_refused_by_name() -> None:
    found = validate_document(document(9))
    assert [v.pointer for v in found] == ["/cells/8"]
    assert "cells" in found[0].message
    assert dict(READABILITY_BUDGET["coverage"])["cells"] == 8
    assert not validate_document(document(8))


def test_one_cell_and_a_duplicate_id_are_refused_at_their_pointers() -> None:
    assert [v.pointer for v in validate_document(document(1))] == ["/cells"]
    twice = document(2)
    twice["cells"][1]["id"] = "c0"
    assert [v.pointer for v in validate_document(twice)] == ["/cells/1/id"]


def test_overlap_of_area_is_refused_with_its_reason() -> None:
    found = validate_document(document(overlap_of="area"))
    assert "fraction of the diameter" in found[0].message


def test_centre_marks_default_on_and_switch_off() -> None:
    assert len(ELLIPSE.findall(render(document()))) == 8
    assert len(ELLIPSE.findall(render(document(centre_marks=False)))) == 4


def test_the_note_is_drawn() -> None:
    assert "solapament 15-20 %" in render(document(note="solapament 15-20 %"))


@pytest.mark.parametrize("path", REFERENCES, ids=lambda p: p.stem)
def test_every_reference_is_valid_and_renders(path: Path) -> None:
    source = json.loads(path.read_text(encoding="utf-8"))
    assert not validate_document(source)
    assert "<svg" in render(source)


def test_there_are_three_references() -> None:
    assert len(REFERENCES) >= 3
