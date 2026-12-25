"""The bounds a document, a theme and a drawing have, each from a case that had none.

Every case here hung, crashed or wrote a broken SVG in 0.7.0 (issues #357 to #366).
"""

from __future__ import annotations

import copy
import json
import math
import tracemalloc
from pathlib import Path
from typing import Any

import pytest
from mutations import paths

from drawspec import EmitError, FitError, ThemeError, load_theme, render
from drawspec.browser import handle
from drawspec.build import build
from drawspec.charts import _scale_for
from drawspec.deadline import check, within
from drawspec.emit import format_number
from drawspec.errors import DeadlineError, DrawspecError
from drawspec.examples import EXAMPLES
from drawspec.fence import FenceError, draw_fence
from drawspec.render import render_text
from drawspec.schema import Axis, parse_document, validate_document
from drawspec.schema._limits import MAX_DEPTH, MAX_TOTAL_TEXT, MAX_VALUES, limit_violation

WORDS = {"text", "label", "title", "name", "caption", "detail", "note", "address"}
FLOW = {"version": 1, "kind": "flow", "nodes": [{"id": "a", "text": "A"}], "edges": []}


def _pointers(document: dict[str, Any]) -> list[str]:
    return [violation.pointer for violation in validate_document(document)]


def _matrix(cell: dict[str, Any], **fields: Any) -> dict[str, Any]:
    first = {"text": "Fix", "column": 0, "row": 0}
    return {"version": 1, "kind": "matrix", "cells": [first, {"text": "Accept", **cell}], **fields}


HEADINGS = {"columns": ["Likely", "Unlikely"], "rows": ["Severe", "Minor"]}


@pytest.mark.parametrize(
    ("cell", "pointer"),
    [
        ({"column": 1, "row": 5}, "/cells/1/row"),
        ({"column": 2, "row": 1}, "/cells/1/column"),
        ({"column": 1, "row": 1, "down": 2}, "/cells/1/down"),
        ({"column": 1, "row": 1, "across": 10**9}, "/cells/1/across"),
    ],
)
def test_a_matrix_cell_past_its_headings_is_refused(cell: dict[str, Any], pointer: str) -> None:
    assert _pointers(_matrix(cell, **HEADINGS)) == [pointer]


def test_a_matrix_without_headings_grows_to_its_cells_but_not_without_end() -> None:
    assert "Accept" in render(_matrix({"column": 3, "row": 2}))
    assert _pointers(_matrix({"column": 0, "row": 10**9})) == ["/cells/1/row"]


def _slowest_labels(kind: str) -> list[dict[str, Any]]:
    """The kind's example once per place a label goes, that label at the longest allowed."""
    found = {}
    for path in paths(EXAMPLES[kind]):
        document: Any = copy.deepcopy(dict(EXAMPLES[kind]))
        parent = document
        for step in path[:-1]:
            parent = parent[step]
        if path[-1] in WORDS and isinstance(parent[path[-1]], str):
            parent[path[-1]] = ("x " * 1000).strip()
            found[tuple("*" if isinstance(step, int) else step for step in path)] = document
    return list(found.values())


@pytest.mark.parametrize("kind", sorted(EXAMPLES))
def test_the_longest_label_is_drawn_or_refused_in_seconds(kind: str) -> None:
    for document in _slowest_labels(kind):
        with within(30):  # about 5 s at worst on a laptop; it was minutes
            try:
                render(document)
            except DeadlineError:
                raise
            except DrawspecError:
                pass


@pytest.mark.parametrize("kind", ["tree", "cycle"])
def test_an_edge_written_twice_is_refused_at_the_second(kind: str) -> None:
    nodes = [{"id": name, "text": name} for name in "abc"]
    edges = [{"from": "a", "to": "b"}, {"from": "a", "to": "c"}, {"from": "a", "to": "b"}]
    document = {"version": 1, "kind": kind, "nodes": nodes, "edges": edges}
    assert "/edges/2" in _pointers(document)


def test_a_tree_has_an_edge_budget() -> None:
    nodes = [{"id": f"n{i}", "text": "N"} for i in range(9)]
    edges = [{"from": "n0", "to": f"n{i}"} for i in range(1, 9)]
    edges += [{"from": "n1", "to": f"n{i}"} for i in range(2, 9)]
    edges += [{"from": "n2", "to": "n3"}, {"from": "n2", "to": "n4"}]
    document = {"version": 1, "kind": "tree", "nodes": nodes, "edges": edges}
    assert _pointers(document) == ["/edges/16"]


def test_a_number_too_small_to_divide_by_is_refused_at_its_field() -> None:
    chart = copy.deepcopy(dict(EXAMPLES["chart"]))
    chart["axes"]["horizontal"] |= {"min": 0, "max": 1e-308}
    assert "/axes/horizontal/max" in _pointers(chart)
    sankey = copy.deepcopy(dict(EXAMPLES["sankey"]))
    sankey["flows"][0]["amount"] = 1e-308
    assert "/flows/0/amount" in _pointers(sankey)


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_a_coordinate_that_is_not_finite_is_never_written(value: float) -> None:
    with pytest.raises(EmitError, match="too far apart"):
        format_number(value)


@pytest.mark.parametrize("kind", ["chart", "scatter"])
def test_an_axis_with_no_room_for_a_tick_is_refused_rather_than_stepped_forever(kind: str) -> None:
    document = copy.deepcopy(dict(EXAMPLES[kind]))
    document["axes"]["vertical"] |= {"min": 1, "max": 1 + 3e-16}
    with within(10), pytest.raises(DrawspecError, match="too close together"):
        render(document)


def _nested(depth: int) -> dict[str, Any]:
    branch: dict[str, Any] = {"text": "x"}
    for _ in range(depth):
        branch = {"text": "x", "branches": [branch]}
    return {**EXAMPLES["mindmap"], "branches": [branch, {"text": "y"}]}


def test_nesting_past_any_kind_is_a_violation_not_a_recursion_error() -> None:
    (violation,) = validate_document(_nested(3000))
    assert f"past the {MAX_DEPTH}" in violation.message


def test_a_fence_too_deep_for_python_to_read_names_its_line() -> None:
    with pytest.raises(FenceError, match=r"^page\.md:3: "):
        draw_fence("[" * 200_000, where="page.md:3")


def test_the_whole_document_has_a_size() -> None:
    too_many = {**FLOW, "nodes": [{"id": f"n{i}", "text": "x"} for i in range(MAX_VALUES // 3)]}
    too_long = {**FLOW, "nodes": [{"id": "n", "text": "x" * (MAX_TOTAL_TEXT + 1)}]}
    for document, what in ((too_many, "values"), (too_long, "characters of text")):
        (violation,) = validate_document(document)
        assert violation.pointer == "" and what in violation.message


def test_measuring_a_document_costs_no_more_memory_than_the_document() -> None:
    document = {**FLOW, "k" * 10_000: [None] * 2000}
    tracemalloc.start()
    assert limit_violation(document) is None
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 100_000  # one pointer per pending value took 20 MB


@pytest.mark.parametrize(("pinned", "kept"), [("minimum", "low"), ("maximum", "high")])
def test_a_flat_series_keeps_the_bound_the_author_pinned(pinned: str, kept: str) -> None:
    scale = _scale_for(Axis(label="Load", **{pinned: 1e11}), [1e11, 1e11])  # type: ignore[arg-type]
    assert getattr(scale, kept) == 1e11 and scale.high - scale.low == 1


def test_a_sketch_number_keeps_its_own_range() -> None:
    assert load_theme({"version": 1, "sketch": {"repass_min": 2000, "roughness": 1e-4}})


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("fit", "scale_max", 1e9),
        ("scale", "body", 1e308),
        ("scale", "label", 1e-308),
        ("canvas", "width", 1e308),
        ("box", "padding", [1e9, 1, 1, 1]),
        ("edge", "stroke_width", 1e9),
        ("edge", "clearance", math.nan),
    ],
)
def test_a_theme_number_out_of_range_names_its_key(section: str, key: str, value: Any) -> None:
    with pytest.raises(ThemeError, match=rf"\[{section}\] {key}"):
        load_theme({"version": 1, section: {key: value}})


def test_a_role_line_width_out_of_range_names_its_key() -> None:
    with pytest.raises(ThemeError, match="stroke_width"):
        load_theme({"version": 1, "edge_role": {"flow": {"stroke_width": 1e9}}})


def test_a_deadline_stops_a_drawing_and_only_inside_its_block() -> None:
    with pytest.raises(DeadlineError), within(0):
        render(FLOW)
    with pytest.raises(DeadlineError), within(0):
        render_text(parse_document(FLOW))
    check()
    assert render(FLOW)
    assert not issubclass(DeadlineError, FitError)  # the fit loop must not retry past it


def test_the_playground_reports_a_drawing_that_takes_too_long(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("drawspec.browser.RENDER_SECONDS", 0.0)
    assert json.loads(handle(json.dumps({"document": FLOW})))["error"]["type"] == "DeadlineError"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project directory to build in, with a theme inside it and one outside."""
    root = tmp_path / "project"
    (root / "docs").mkdir(parents=True)
    for path in (root / "house.toml", tmp_path / "outside.toml"):
        path.write_text("version = 1\n", encoding="utf-8")
    (root / "link.toml").symlink_to(tmp_path / "outside.toml")
    monkeypatch.chdir(root)
    return root


OUTSIDE = [
    "../outside.toml",
    "../missing.toml",
    "link.toml",
    "/etc/hostname",
    "~nobody-here/x.toml",
]


def _built(project: Path, theme: str) -> str:
    document = project / "a.drawspec.json"
    document.write_text(json.dumps({**FLOW, "theme": theme}), encoding="utf-8")
    (outcome,) = build([document])
    return outcome.error


@pytest.mark.parametrize("theme", OUTSIDE)
def test_a_document_or_fence_may_not_name_a_theme_outside_the_project(
    project: Path, theme: str
) -> None:
    assert "is not available here" in _built(project, theme)
    with pytest.raises(FenceError, match="is not available here"):
        draw_fence(json.dumps(FLOW), f"theme={theme}")
    with pytest.raises(FenceError, match="is not available here"):
        draw_fence(json.dumps({**FLOW, "theme": theme}))


def test_bundled_and_project_themes_and_the_owners_own_path_still_load(project: Path) -> None:
    for theme in ("blueprint", "house.toml"):
        assert not _built(project, theme)
        assert draw_fence(json.dumps(FLOW), f"theme={theme}")
    assert draw_fence(json.dumps(FLOW), theme="../outside.toml")
    (outcome,) = build([project / "a.drawspec.json"], "../outside.toml")
    assert not outcome.error
