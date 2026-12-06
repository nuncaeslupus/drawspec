"""The `coverage` kind: equal circles on a lattice with a declared overlap.

The overlap is a fraction of the diameter, and it is what the geometry is built
from: the centres of two neighbours are `2r(1 - overlap)` apart, so the drawing
cannot say something other than its label. Only lattice neighbours overlap; the
schema refuses an overlap at which two cells that are not neighbours would touch.

**The radius** is the largest the canvas width allows for the cluster, capped so
two cells do not draw as two enormous discs. **A cell's words** sit under its
centre mark (or on the centre, with no mark), wrapped to the part of the circle
no neighbour reaches into. **The note** is wrapped under the cluster.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from drawspec.scene import Ellipse, Item, Primitive, Scene, TextLine, TextSpan, moved, tag_since
from drawspec.schema import Document
from drawspec.schema.kind_coverage import coverage_lattice
from drawspec.text.measure import TextMeasurer
from drawspec.text.wrap import TextBlock, wrap
from drawspec.theme import Theme

#: The widest a radius gets, as a share of the canvas width: two cells in a row
#: stay circles beside each other rather than filling the page.
RADIUS_CAP: Final = 0.22

#: The centre mark's radius, and the gap under it to the cell's words, in units
#: (a unit being the body size over eleven).
MARK: Final = 3.5
GAP: Final = 5.0
NOTE_GAP: Final = 10.0


@dataclass(frozen=True)
class CoverageDrawing:
    """A drawn coverage, with the numbers its tests measure."""

    scene: Scene
    radius: float
    centres: tuple[tuple[float, float], ...]
    """Each cell's centre in the scene, in the order the cells are written."""


def coverage_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as equal circles on a lattice."""
    return coverage_drawing(document, theme, measurer).scene


def coverage_drawing(document: Document, theme: Theme, measurer: TextMeasurer) -> CoverageDrawing:
    """Place the circles `2r(1 - overlap)` apart and write each cell's words."""
    unit = theme.scale["body"] / 11
    overlap = document.coverage_overlap
    cells = document.coverage_cells
    lattice = coverage_lattice(document.coverage_layout, len(cells))
    step = 2 * (1 - overlap)  # centre distance, in radii
    span = max(x for x, _ in lattice) - min(x for x, _ in lattice)
    width = theme.canvas.width
    radius = min(width / (span * step + 2), width * RADIUS_CAP)
    centres = tuple((x * step * radius, y * step * radius) for x, y in lattice)

    words = max(1.6 * radius * (1 - 2 * overlap), 0.6 * radius)
    primitives: list[Primitive] = []
    texts: list[Primitive] = []
    for index, (cell, (cx, cy)) in enumerate(zip(cells, centres, strict=True)):
        drawn, written = len(primitives), len(texts)
        primitives.append(Ellipse(cell.role, cx=cx, cy=cy, rx=radius, ry=radius))
        if document.coverage_centre_marks:
            primitives.append(
                Ellipse(
                    "step",
                    cx=cx,
                    cy=cy,
                    rx=MARK * unit,
                    ry=MARK * unit,
                    fill="solid",
                    fill_colour="currentColor",
                )
            )
        if cell.text:
            block = wrap(cell.text, words, measurer, theme=theme, level="body")
            top = (
                cy + (MARK + GAP) * unit
                if document.coverage_centre_marks
                else cy - block.height / 2
            )
            texts.extend(_lines(block, cx, top, cell.role))
        item = Item.entry("cell", cell.id or index)
        tag_since(primitives, drawn, item)
        tag_since(texts, written, item)

    left = min(x for x, _ in centres) - radius
    right = max(x for x, _ in centres) + radius
    top = min(y for _, y in centres) - radius
    bottom = max(y for _, y in centres) + radius
    if document.coverage_note:
        block = wrap(document.coverage_note, right - left, measurer, theme=theme, level="body")
        note_top = bottom + NOTE_GAP * unit
        texts.extend(_lines(block, (left + right) / 2, note_top, "step"))
        bottom = note_top + block.height
    dx, dy = -left, -top
    scene = Scene(
        width=right - left,
        height=bottom - top,
        primitives=tuple(moved(primitive, dx, dy) for primitive in (*primitives, *texts)),
        title=document.title,
        description=document.description,
    )
    return CoverageDrawing(
        scene=scene,
        radius=radius,
        centres=tuple((x + dx, y + dy) for x, y in centres),
    )


def _lines(block: TextBlock, x: float, top: float, role: str) -> list[TextLine]:
    found: list[TextLine] = []
    for index, line in enumerate(block.lines):
        spans = tuple(
            TextSpan(text=span.text, font=span.font, weight=span.weight)
            for span in line.spans
            if span.text
        )
        if spans:
            found.append(
                TextLine(role, x=x, y=top + block.baseline(index), spans=spans, anchor="middle")
            )
    return found
