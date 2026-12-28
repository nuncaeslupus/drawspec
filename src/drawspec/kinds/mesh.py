"""The `mesh` kind: a part cut into finite elements, shaded by an amount.

The finite element figure: a beam held in a wall, or a plate with a hole, its triangles
or quads dark where the stress is high. The author says how the amount changes `along`
the part and `across` it, a few numbers each, and the drawing runs smoothly between them;
an element takes the amount at its middle, on the theme's ramp, whose order greyscale
keeps. **It is an illustration**, not a solver: nothing is computed from the load.

The wall comes first, then the elements a column at a time, then the load and the key,
each an item, so a figure revealed in order is built from the wall outwards.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from drawspec.kinds.plotting import Page, Point, rounded
from drawspec.scene import Item, Path, Polygon, Scene
from drawspec.schema import Document
from drawspec.schema._maths import Mesh
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme

#: A beam's length and its height at the thick end, and a plate's side, as shares of
#: the width.
BEAM: Final = (0.66, 0.2)
PLATE: Final = 0.46
#: The hole's radius, as a share of the plate's half side.
HOLE: Final = 0.3

#: Lengths in units.
WALL: Final = 9.0
"""How far a wall's hatching stands behind it."""

WALL_OVER: Final = 10.0
"""How far a wall runs past the beam, above and below."""

LOAD: Final = 30.0
GAP: Final = 6.0
SWATCH: Final = (22.0, 10.0)

#: How the arrows of a load spread over a side.
ARROWS: Final = 5

#: Amounts closer than this are one: the ramp's step does not hang on the last bit.
SAME: Final = 1e-9


def smooth(values: Sequence[float], t: float) -> float:
    """`values`, evenly spaced from 0 to 1, read at `t`; 1 when there are none."""
    if not values:
        return 1.0
    place = min(max(t, 0.0), 1.0) * (len(values) - 1)
    index = min(int(place), len(values) - 2)
    return values[index] + (values[index + 1] - values[index]) * (place - index)


def corner(mesh: Mesh, i: int, j: int) -> Point:
    """Node `i` along and `j` across, with the beam 1 long or the plate 2 wide; y down."""
    if mesh.outline == "beam":
        t = i / mesh.columns
        tall = BEAM[1] / BEAM[0] * (1 - (1 - mesh.taper) * t)
        return t, (j / mesh.rows - 0.5) * tall
    angle = 2 * math.pi * i / mesh.columns
    x, y = math.cos(angle), -math.sin(angle)
    # The rows open out from the hole: thin where the stress changes fast.
    out = (j / mesh.rows) ** 1.4
    rim = 1 / max(abs(x), abs(y))
    r = HOLE + (rim - HOLE) * out
    return x * r, y * r


def elements(mesh: Mesh) -> list[tuple[int, tuple[Point, ...], float]]:
    """Every element: its column, its corners and its amount."""
    found: list[tuple[int, tuple[Point, ...], float]] = []
    for i in range(mesh.columns):
        for j in range(mesh.rows):
            nodes = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            if mesh.elements == "quads":
                cells = [nodes]
            elif (i + j) % 2:
                cells = [[nodes[0], nodes[1], nodes[3]], [nodes[1], nodes[2], nodes[3]]]
            else:
                cells = [[nodes[0], nodes[1], nodes[2]], [nodes[0], nodes[2], nodes[3]]]
            for cell in cells:
                along = sum(p for p, _ in cell) / len(cell) / mesh.columns
                across = sum(q for _, q in cell) / len(cell) / mesh.rows
                amount = smooth(mesh.along, along) * smooth(mesh.across, across)
                found.append((i, tuple(corner(mesh, p, q) for p, q in cell), amount))
    return found


def steps(amounts: Sequence[float], count: int) -> list[int]:
    """Which of `count` even bands, lowest first, each amount falls in."""
    low, high = min(amounts), max(amounts)
    if high - low <= SAME * max(abs(low), abs(high)):
        return [count // 2] * len(amounts)
    return [min(count - 1, int((a - low) / (high - low) * count + SAME)) for a in amounts]


def mesh_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as a part cut into elements."""
    assert document.mesh is not None  # noqa: S101 - type narrowing only
    mesh = document.mesh
    page = Page(document, theme, measurer)
    ramp = theme.mark.ramp
    scale = page.width * (BEAM[0] if mesh.outline == "beam" else PLATE / 2)
    cells = elements(mesh)
    shaded = bool(mesh.along or mesh.across)
    bands = steps([amount for _, _, amount in cells], len(ramp))
    if mesh.fixed != "none":
        _walls(page, mesh, scale)
    ruled: set[tuple[Point, Point]] = set()
    for (column, corners, _), band in zip(cells, bands, strict=True):
        item = Item.entry("column", f"column-{column + 1}")
        points = rounded((x * scale, y * scale) for x, y in corners)
        if shaded:
            page.add(_patch(points, ramp[band]), item=item)
        for first, second in zip(points, (*points[1:], points[0]), strict=True):
            side = (min(first, second), max(first, second))
            if side not in ruled:  # two elements share it: one line, not two
                ruled.add(side)
                page.add(Path("link", points=side), item=item)
    _rims(page, mesh, scale)
    if mesh.load != "none":
        _load(page, mesh, scale)
    if mesh.low or mesh.high:
        _key(page, mesh, scale)
    return page.scene()


def _patch(points: tuple[Point, ...], tone: float) -> Polygon:
    """An area of the page's ink at `tone`, with no line round it."""
    return Polygon(
        "step",
        points=points,
        fill="solid",
        fill_colour="currentColor",
        fill_opacity=tone,
        region=True,
    )


def _rims(page: Page, mesh: Mesh, scale: float) -> None:
    """The part's own outline, heavier than the elements' lines, drawn with them."""
    item = Item.entry("outline", "outline")
    rings: list[list[Point]]
    if mesh.outline == "beam":
        n, m = mesh.columns, mesh.rows
        rings = [[corner(mesh, *p) for p in ((0, 0), (n, 0), (n, m), (0, m), (0, 0))]]
    else:
        around = range(mesh.columns + 1)
        rings = [
            [corner(mesh, i, 0) for i in around],
            [(1.0, -1.0), (1.0, 1.0), (-1.0, 1.0), (-1.0, -1.0), (1.0, -1.0)],
        ]
    for ring in rings:
        page.add(Path("flow", points=rounded((x * scale, y * scale) for x, y in ring)), item=item)


def _walls(page: Page, mesh: Mesh, scale: float) -> None:
    unit = page.unit
    item = Item.entry("fixed", "fixed")
    sides = [("left", 0, -1), ("right", mesh.columns, 1)]
    for name, column, out in sides:
        if mesh.fixed not in (name, "both"):
            continue
        x = column / mesh.columns * scale
        tall = corner(mesh, column, mesh.rows)[1] * scale + WALL_OVER * unit
        page.add(Path("strong", points=rounded([(x, -tall), (x, tall)])), item=item)
        count = max(4, round(2 * tall / (8 * unit)))
        for k in range(count):
            y = -tall + (k + 0.5) * 2 * tall / count
            back = (x + out * WALL * unit, y + WALL * unit * 0.6)
            page.add(Path("link", points=rounded([(x, y - WALL * unit * 0.2), back])), item=item)


def _load(page: Page, mesh: Mesh, scale: float) -> None:
    unit = page.unit
    item = Item.entry("load", "load")
    long, gap = LOAD * unit, 3 * unit
    if mesh.load == "tip":
        x, y = scale, corner(mesh, mesh.columns, 0)[1] * scale
        page.arrow([(x, y - gap - long), (x, y - gap)], "strong", item)
        words = (x, y - gap - long - gap, "middle", "bottom")
    elif mesh.load == "top":
        high = -BEAM[1] / BEAM[0] / 2 * scale - gap - long
        for k in range(ARROWS + 2):
            t = (k + 0.5) / (ARROWS + 2)
            x = t * scale
            y = -BEAM[1] / BEAM[0] / 2 * (1 - (1 - mesh.taper) * t) * scale
            page.arrow([(x, high), (x, y - gap)], "flow", item)
        page.add(Path("flow", points=rounded([(0.0, high), (scale, high)])), item=item)
        words = (scale / 2, high - gap, "middle", "bottom")
    else:
        beam = mesh.outline == "beam"
        tall = (corner(mesh, mesh.columns, mesh.rows)[1] if beam else 1.0) * scale
        ends = [(scale, 1)]
        if mesh.fixed == "none":
            ends.append((0.0 if beam else -scale, -1))
        count = 3 if beam else ARROWS
        for x, out in ends:
            for k in range(count):
                y = -tall + (k + 0.5) * 2 * tall / count
                start = x + out * gap
                page.arrow([(start, y), (start + out * long, y)], "flow", item)
        words = (scale + 2 * gap + long, 0.0, "start", "middle")
    if mesh.load_text:
        x, y, across, up = words
        page.write(
            mesh.load_text,
            x,
            y,
            across=across,
            up=up,
            level="body",
            limit=page.width * 0.2,
            item=item,
        )


def _key(page: Page, mesh: Mesh, scale: float) -> None:
    unit = page.unit
    item = Item.entry("key", "key")
    wide, tall = SWATCH[0] * unit, SWATCH[1] * unit
    ramp = page.theme.mark.ramp
    beam = mesh.outline == "beam"
    middle = scale / 2 if beam else 0.0
    bottom = (BEAM[1] / BEAM[0] / 2 if beam else 1.0) * scale
    top = bottom + (WALL_OVER if mesh.fixed != "none" else 0) * unit + 3 * GAP * unit
    left = middle - wide * len(ramp) / 2
    for index, tone in enumerate(ramp):
        x = left + index * wide
        box = rounded([(x, top), (x + wide, top), (x + wide, top + tall), (x, top + tall)])
        page.add(_patch(box, tone), Path("link", points=(*box, box[0])), item=item)
    y = top + tall / 2
    page.write(mesh.low, left - GAP * unit, y, across="end", item=item)
    page.write(mesh.high, left + wide * len(ramp) + GAP * unit, y, across="start", item=item)
