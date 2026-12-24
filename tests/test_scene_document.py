"""`scene_document`, `outline` and `grows_from`: a drawing as pieces, for a tool that
draws or animates it itself."""

from __future__ import annotations

import json
import math
import pathlib
from typing import Any

import pytest

import drawspec
from drawspec import scene as scenes
from drawspec.emit import emit, outline
from drawspec.examples import EXAMPLES
from drawspec.render import render_document, scene_document
from drawspec.scene import Ellipse, Path, Polygon, Primitive, Rect, TextLine, TextRun, moved
from drawspec.schema import Document, parse_document
from drawspec.theme import load_theme

REFERENCE = pathlib.Path(__file__).parent.parent / "docs" / "reference"
TEXT = (TextRun, TextLine)


DOCUMENTS = [(kind, dict(document)) for kind, document in EXAMPLES.items()]


def _parsed(document: dict[str, Any]) -> Document:
    return parse_document({**document, "sketch": False})


@pytest.mark.parametrize(("kind", "document"), DOCUMENTS)
def test_scene_document_every_kind_emits_same_svg(kind: str, document: dict[str, Any]) -> None:
    parsed = _parsed(document)
    fitted = scene_document(parsed)
    links = dict(parsed.links)
    assert emit(fitted.value, fitted.theme, links=links) == render_document(parsed), kind


@pytest.mark.parametrize(("kind", "document"), DOCUMENTS)
def test_every_piece_of_every_kind_has_an_outline(kind: str, document: dict[str, Any]) -> None:
    fitted = scene_document(_parsed(document))
    for primitive in fitted.value.primitives:
        if not isinstance(primitive, TEXT):
            points, _ = outline(primitive, fitted.theme)
            assert len(points) >= 2, (kind, primitive)


def test_every_shape_has_an_outline() -> None:
    """A shape added to `scene` later must be taught to `outline` too."""
    samples: dict[type[Primitive], Primitive] = {
        Rect: Rect("step", x=1, y=2, width=30, height=20),
        Ellipse: Ellipse("step", cx=5, cy=5, rx=4, ry=3),
        Polygon: Polygon("step", points=((0, 0), (4, 0), (4, 4))),
        Path: Path("flow", points=((0, 0), (9, 0))),
    }
    shapes = {
        value
        for value in vars(scenes).values()
        if isinstance(value, type) and issubclass(value, Primitive) and value is not Primitive
    } - set(TEXT)
    assert shapes == set(samples)
    theme = load_theme(None)
    closed = {type(s): outline(s, theme)[1] for s in samples.values()}
    assert closed == {Rect: True, Ellipse: True, Polygon: True, Path: False}


def test_outline_text_is_refused() -> None:
    with pytest.raises(TypeError, match="TextRun"):
        outline(TextRun("step", text="A"), load_theme(None))


def test_outline_rect_follows_the_theme_corner_radius() -> None:
    theme = load_theme(None)
    radius = theme.box.corner_radius
    assert radius > 0
    points, closed = outline(Rect("step", x=0, y=0, width=100, height=40), theme)
    assert closed
    assert (0.0, 0.0) not in points
    assert min(math.hypot(x, y) for x, y in points) == pytest.approx(
        radius * (math.sqrt(2) - 1), abs=0.05
    )
    assert (min(x for x, _ in points), max(x for x, _ in points)) == pytest.approx((0, 100))


def _bars(document: dict[str, Any]) -> list[Polygon]:
    fitted = scene_document(parse_document(document))
    return [p for p in fitted.value.primitives if isinstance(p, Polygon) and p.grows_from]


def test_outline_narrow_box_limits_each_radius_to_its_own_half_side() -> None:
    """SVG clamps `rx` and `ry` apart, so a tall pill has elliptical corners."""
    points, _ = outline(Rect("terminal", x=0, y=0, width=20, height=100), load_theme(None))
    assert max(x for x, _ in points) == pytest.approx(20)
    assert all(y == pytest.approx(50) for x, y in points if x > 19.999)


def _on_outline(bar: Polygon) -> bool:
    return all(
        any(math.dist(point, corner) < 1e-6 for corner in bar.points) for point in bar.grows_from
    )


def _chart(rows: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    axes = {"horizontal": {"label": "Q"}, "vertical": {"label": "N"}}
    return {"version": 1, "kind": "chart", "axes": axes, "series": rows, **more}


def test_grows_from_column_is_its_side_on_the_baseline() -> None:
    row = {"name": "A", "mark": "bar", "data": [[1, 30], [2, -10]]}
    up, down = _bars(_chart([row]))
    assert _on_outline(up) and _on_outline(down)
    assert up.grows_from[0][1] == max(y for _, y in up.points)
    assert down.grows_from[0][1] == min(y for _, y in down.points)
    assert up.grows_from[0][1] == pytest.approx(down.grows_from[0][1])


def test_grows_from_stacked_segment_is_the_segment_below() -> None:
    rows = [
        {"name": n, "mark": "bar", "stack": "s", "data": [[1, v], [2, v]]}
        for n, v in (("A", 10), ("B", 20))
    ]
    bars = _bars(_chart(rows))
    first, second = bars[0], bars[2]
    assert second.grows_from[0][1] == pytest.approx(min(y for _, y in first.points))


def test_grows_from_across_bar_is_its_side_on_the_axis() -> None:
    document = json.loads((REFERENCE / "chart-across.json").read_text(encoding="utf-8"))
    document["series"][0]["data"][1][0] *= -1
    bars = _bars(document)
    assert len(bars) == 6
    for i, bar in enumerate(bars):
        assert _on_outline(bar)
        edge = (max if i == 1 else min)(x for x, _ in bar.points)
        assert [x for x, _ in bar.grows_from] == [edge, edge]


def test_grows_from_waterfall_bar_is_where_it_starts() -> None:
    bars = _bars(dict(EXAMPLES["waterfall"]))
    assert len(bars) == len(EXAMPLES["waterfall"]["bars"])
    assert all(_on_outline(bar) for bar in bars)
    for bar, row in zip(bars, EXAMPLES["waterfall"]["bars"], strict=True):
        falls = row.get("amount", 0) < 0
        edge = (min if falls else max)(y for _, y in bar.points)
        assert [y for _, y in bar.grows_from] == [edge, edge]


@pytest.mark.parametrize("kind", ["pie", "sunburst"])
def test_grows_from_sector_is_the_centre_of_the_disc(kind: str) -> None:
    sectors = _bars(dict(EXAMPLES[kind]))
    assert len(sectors) >= 2
    (centre,) = {tuple(round(v, 3) for v in s.grows_from[0]) for s in sectors}
    assert all(len(s.grows_from) == 1 for s in sectors)
    reach = {round(max(math.dist(centre, p) for p in s.points), 1) for s in sectors}
    assert kind != "pie" or len(reach) == 1


def test_grows_from_moves_with_the_shape() -> None:
    shape = Polygon("step", points=((0, 0), (4, 0), (4, 4)), grows_from=((0, 0), (4, 0)))
    after = moved(shape, 10, 5)
    assert isinstance(after, Polygon)
    assert after.grows_from == ((10, 5), (14, 5))


def test_scene_document_uses_the_document_width_and_the_given_theme() -> None:
    document = parse_document({**EXAMPLES["flow"], "width": 900})
    theme = load_theme("accent")
    fitted = drawspec.scene_document(document, theme)
    assert fitted.theme.canvas.width == 900
    assert fitted.theme.box == theme.box
    assert fitted.value.primitives
