"""The `transform` kind: what a two-by-two matrix does to the plane.

A shape before, an arrow with the map's name, and the shape after: the unit circle and
the ellipse it becomes, the unit square and its parallelogram, or a grid. The result is
computed from the matrix, and every panel is drawn at one scale, so a stretch by two
is twice as long on the page.

On a circle the two arrows are the directions that stay at right angles, `v1` and `v2`,
and what they become, each as long as its stretch: the singular value decomposition's
picture. `"style": "svd"` takes the same map in its three steps, a turn, a stretch along
the axes and a turn.

The panels are items, `before` … `after`, joined by arrows named `before->after`, so a
figure revealed step by step shows the shape, then the map with its result.
"""

from __future__ import annotations

import math
from typing import Final

from drawspec.errors import FitError
from drawspec.kinds.plotting import Page, Point, rounded
from drawspec.linear import Matrix, Pair, apply, svd, times, transposed
from drawspec.scene import Item, Path, Polygon, Scene
from drawspec.schema import Document
from drawspec.schema._maths import Transform
from drawspec.text.measure import TextMeasurer
from drawspec.text.wrap import TextBlock
from drawspec.theme import Theme

#: The largest a panel is, as a share of the width; and lengths in units.
PANEL_SHARE: Final = 0.36
ARROW: Final = 28.0
GAP: Final = 6.0
AXIS_OVER: Final = 6.0
UNIT_MIN: Final = 13.0
"""The least the unit length is drawn: under it the shape before is a dot."""

#: A stretch, as every text writes it.
SIGMA: Final = "\N{GREEK SMALL LETTER SIGMA}"

CIRCLE_PIECES: Final = 96
GRID_REACH: Final = 2

IDENTITY: Final[Matrix] = ((1.0, 0.0), (0.0, 1.0))


def stages(transform: Transform) -> list[tuple[str, Matrix, str]]:
    """Each panel: its name, the map so far, and what the arrow into it says."""
    if transform.style == "map":
        return [("before", IDENTITY, ""), ("after", transform.matrix, transform.name)]
    parts = svd(transform.matrix)
    turned = transposed(parts.v)
    stretched = times(((parts.stretch[0], 0.0), (0.0, parts.stretch[1])), turned)
    return [
        ("before", IDENTITY, ""),
        ("turned", turned, "Vᵀ"),
        ("stretched", stretched, "Σ"),
        ("after", transform.matrix, "U"),
    ]


def arrows_of(transform: Transform) -> tuple[tuple[Pair, str], ...]:
    """The two arrows in the first panel, with their names."""
    if transform.shape == "circle":
        (a, b), (c, d) = svd(transform.matrix).v
        return (((a, c), "v₁"), ((b, d), "v₂"))
    return (((1.0, 0.0), "e₁"), ((0.0, 1.0), "e₂"))


def _outlines(shape: str, matrix: Matrix) -> list[list[Pair]]:
    if shape == "circle":
        steps = [2 * math.pi * i / CIRCLE_PIECES for i in range(CIRCLE_PIECES)]
        return [[apply(matrix, (math.cos(a), math.sin(a))) for a in steps]]
    if shape == "square":
        return [[apply(matrix, p) for p in ((0, 0), (1, 0), (1, 1), (0, 1))]]
    r = GRID_REACH
    lines = [[(float(k), -float(r)), (float(k), float(r))] for k in range(-r, r + 1)]
    lines += [[(-float(r), float(k)), (float(r), float(k))] for k in range(-r, r + 1)]
    return [[apply(matrix, p) for p in line] for line in lines]


def transform_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as a shape before and after its map."""
    assert document.transform is not None  # noqa: S101 - type narrowing only
    content = document.transform
    page = Page(document, theme, measurer)
    unit = page.unit
    panels = stages(content)
    first = arrows_of(content)
    margins = [
        AXIS_OVER * unit
        + (
            GAP * unit
            + max(
                page.block(_image_name(content, name, w), page.width, "body").width
                for _, w in first
            )
            if content.labels
            else 0.0
        )
        for name, _, _ in panels
    ]
    gaps = [
        max(ARROW * unit, page.block(words, page.width, "body").width) + 2 * GAP * unit
        for _, _, words in panels[1:]
    ]
    shapes = [_outlines(content.shape, matrix) for _, matrix, _ in panels]
    # Each panel is as wide as what it holds, both sides of its origin alike.
    reach = [
        (
            max(1e-6, *(abs(x) for part in shape for x, _ in part)),
            max(1e-6, *(abs(y) for part in shape for _, y in part)),
        )
        for shape in shapes
    ]
    reach = [(max(x, 0.5), max(y, 0.5)) for x, y in reach]
    free = page.width - sum(gaps) - 2 * sum(margins)
    scale = min(
        free / (2 * sum(x for x, _ in reach)),
        page.width * PANEL_SHARE / (2 * max(max(pair) for pair in reach)),
    )
    if scale < UNIT_MIN * unit:
        raise FitError(
            "beside so large a stretch the unit shape is too small to read. Multiply the "
            "matrix by a smaller number, or give the document more `width`."
        )
    left = 0.0
    before = ""
    for index, ((name, matrix, words), shape, (wide, tall)) in enumerate(
        zip(panels, shapes, reach, strict=True)
    ):
        if index:
            item = Item.edge(index - 1, before, name)
            end = left + gaps[index - 1]
            page.arrow([(left + GAP * unit, 0.0), (end - GAP * unit, 0.0)], item=item)
            page.write(words, (left + end) / 2, -GAP * unit, up="bottom", level="body", item=item)
            left = end
        half = wide * scale + margins[index]
        _panel(page, content, name, matrix, shape, (left + half, half, tall * scale), scale, first)
        left += 2 * half
        before = name
    return page.scene()


def _panel(
    page: Page,
    content: Transform,
    name: str,
    matrix: Matrix,
    shape: list[list[Pair]],
    place: tuple[float, float, float],
    scale: float,
    arrows: tuple[tuple[Pair, str], ...],
) -> None:
    centre, half, tall = place
    unit = page.unit
    item = Item.node(name)

    def at(point: Pair) -> Point:
        return (centre + point[0] * scale, -point[1] * scale)

    over = AXIS_OVER * unit
    page.add(
        Path("aside", points=rounded([(centre - half + over, 0.0), (centre + half - over, 0.0)])),
        Path("aside", points=rounded([(centre, -tall - over), (centre, tall + over)])),
        item=item,
    )
    for part in shape:
        points = rounded(at(point) for point in part)
        if content.shape == "grid":
            page.add(Path("link", points=points), item=item)
        else:
            page.add(
                Polygon(
                    "step",
                    points=points,
                    fill="solid",
                    fill_colour="currentColor",
                    fill_opacity=0.08,
                ),
                item=item,
            )
            page.keep_off([*points, points[0]])
    for vector, words in arrows:
        tip = apply(matrix, vector)
        length = math.hypot(*tip) * scale
        if length < page.theme.head_length_for("flow") * 1.2:
            continue  # squashed flat: there is no arrow left to draw
        page.arrow([at((0.0, 0.0)), at(tip)], "flow", item=item)
        if content.labels:
            said = _image_name(content, name, words)
            away = (tip[0] * scale / length, -tip[1] * scale / length)
            x, y = at(tip)
            block = page.block(said, page.width, "body")
            page.write(block, *_past(page, block, (x, y), away), level="body", item=item)


def _past(page: Page, block: TextBlock, tip: Point, away: Point) -> Point:
    """Where a name's middle goes: straight past the tip, or turned aside from a line there."""
    gap = GAP * page.unit * 0.7
    places: list[Point] = []
    for turn in (0, 45, -45, 90, -90):
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        ux, uy = c * away[0] - s * away[1], s * away[0] + c * away[1]
        # Far enough that the word's box clears the tip, whichever way it lies.
        step = gap + min(
            block.width / 2 / max(abs(ux), 1e-6), block.height / 2 / max(abs(uy), 1e-6)
        )
        x, y = tip[0] + ux * step, tip[1] + uy * step
        half = (block.width / 2, block.height / 2)
        if page.clear((x - half[0], y - half[1], x + half[0], y + half[1]), 1.0):
            return x, y
        places.append((x, y))
    return places[0]


def _image_name(content: Transform, panel: str, words: str) -> str:
    """What an arrow is called once the map has reached `panel`."""
    if panel == "before":
        return words
    if content.shape != "circle":
        return content.name + words if len(content.name) == 1 else f"{words}'"
    number = words[-1]
    return {"turned": f"e{number}", "stretched": f"{SIGMA}{number}e{number}"}.get(
        panel, f"{SIGMA}{number}u{number}"
    )
