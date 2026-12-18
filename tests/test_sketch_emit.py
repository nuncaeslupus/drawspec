"""The sketch pass in the emitter: layers, shared edges, items, seeds."""

from __future__ import annotations

import json
import re
from pathlib import Path

from drawspec import render
from drawspec.emit import _Sides, emit
from drawspec.scene import Rect, Scene
from drawspec.theme import SketchConfig, SketchStyle, load_theme

REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "reference"
FLOW = {
    "version": 1,
    "kind": "flow",
    "nodes": [{"id": "a", "text": "Start"}, {"id": "b", "text": "End"}],
    "edges": [{"from": "a", "to": "b"}],
}
CALM = SketchConfig(SketchStyle(on=True, repass=0), seed=0)


def _reference(name: str) -> dict[str, object]:
    loaded: dict[str, object] = json.loads((REFERENCE / f"{name}.json").read_text(encoding="utf-8"))
    return loaded


def _elements(svg: str) -> list[str]:
    drawing = re.sub(r"<defs>.*?</defs>", "", svg)
    return re.findall(r"<(?:path|text|rect|ellipse|polygon)\b[^>]*>", drawing)


def _is_fill(element: str) -> bool:
    return (
        element.startswith("<path") and 'stroke="none"' in element and 'fill="none"' not in element
    )


def test_sketch_fills_precede_strokes() -> None:
    """Gate `strokes_hidden_by_fill == 0`: every fill comes before every stroke."""
    svg = render({**_reference("pie-spending"), "sketch": {"seed": 0}})
    elements = _elements(svg)
    fills = [i for i, e in enumerate(elements) if _is_fill(e)]
    strokes = [i for i, e in enumerate(elements) if 'stroke="none"' not in e and "<path" in e]
    texts = [i for i, e in enumerate(elements) if e.startswith("<text")]
    assert fills and strokes and texts
    assert max(fills) < min(strokes)
    assert max(strokes) < min(texts)


def test_sketch_same_seed_same_svg_and_another_differs() -> None:
    first = render({**FLOW, "sketch": {"seed": 3}})
    assert render({**FLOW, "sketch": {"seed": 3}}) == first
    assert render({**FLOW, "sketch": {"seed": 4}}) != first
    assert 'data-ds-seed="3"' in first


def test_sketch_shared_edge_drawn_once() -> None:
    scene = Scene(
        width=200,
        height=60,
        primitives=(
            Rect(role="step", x=0, y=0, width=100, height=60),
            Rect(role="step", x=100, y=0, width=100, height=60),
        ),
    )
    svg = emit(scene, load_theme(), sketch=CALM)
    assert svg.count('stroke-linecap="round"') == 7


def test_sketch_solid_draws_the_side_a_dashed_neighbour_shares() -> None:
    scene = Scene(
        width=200,
        height=60,
        primitives=(
            Rect(role="group", x=0, y=0, width=100, height=60),
            Rect(role="step", x=100, y=0, width=100, height=60),
        ),
    )
    svg = emit(scene, load_theme(), sketch=CALM)
    paths = re.findall(r'<path d="[^"]*"[^>]*stroke-linecap="round"[^>]*>', svg)
    assert sum("stroke-dasharray" in p for p in paths) == 3
    assert sum("stroke-dasharray" not in p for p in paths) == 4


def test_sketch_items_on_every_path() -> None:
    svg = render({**FLOW, "sketch": {"seed": 1}}, items=True)
    paths = re.findall(r"<path\b[^>]*>", svg)
    assert paths and all("data-ds-item=" in p for p in paths)


def test_sketch_widens_the_viewbox_for_its_ink() -> None:
    def box(svg: str) -> list[float]:
        found = re.search(r'viewBox="([^"]*)"', svg)
        assert found
        return [float(v) for v in found.group(1).split()]

    exact = box(render(FLOW))
    sketched = box(render({**FLOW, "sketch": {"seed": 1}}))
    assert sketched[0] < exact[0] and sketched[2] > exact[2]


def test_sketch_ink_line_is_filled_outlines() -> None:
    config = SketchConfig(SketchStyle(on=True, line="ink", repass=0), seed=0)
    scene = Scene(
        width=100, height=60, primitives=(Rect(role="step", x=0, y=0, width=100, height=60),)
    )
    svg = emit(scene, load_theme(), sketch=config)
    assert "stroke-linecap" not in svg
    assert svg.count('stroke="none"') == 4  # four sides drawn as filled outlines


def test_a_shared_side_is_matched_across_a_rounding_boundary() -> None:
    # Pyodide's libm can put one end a hair either side of a grid boundary.
    sides = _Sides()
    sides.add((10.05 - 1e-12, 20.0), (30.0, 40.0))
    assert sides.has((30.0, 40.0), (10.05 + 1e-12, 20.0))
    assert not sides.has((30.0, 40.0), (10.2, 20.0))
