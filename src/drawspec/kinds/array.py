"""The `array` kind: rows of numbered cells, and what is pointed out in them.

One array at several moments, the way an algorithm is traced, or a code word before and
after a bit is corrected. Every cell of a document is the same size, so the same cell in
the next row is straight below. A mark points at a cell, or brackets a stretch, from
above; a `role` also fills the cells, each role its own way, so which bit was wrong is
read without the colour or the word.

A row is an item, each mark on it another, then the arrow to the next row and that row:
revealed in order, the algorithm runs.
"""

from __future__ import annotations

from typing import Final

from drawspec.errors import FitError
from drawspec.kinds.plotting import Box, Page
from drawspec.scene import Item, Path, Rect, Scene
from drawspec.schema import Document
from drawspec.schema._maths import ArrayMark, ArrayRow
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme

#: Lengths in units, a unit being the body size over eleven.
CELL: Final = 26.0
"""The least a cell is, across and down."""

CELL_PAD: Final = 7.0
POINTER: Final = 15.0
"""How long the arrow from a mark's name to its cell is."""

BRACKET: Final = 5.0
GAP: Final = 5.0
NAME_GAP: Final = 12.0
ARROW: Final = 30.0
ROW_GAP: Final = 18.0

#: How each role fills its cells: the outline's role, the pattern, how much of it shows.
FILLS: Final = {
    "wrong": ("emphasis", "hatch", 1.0),
    "right": ("emphasis", "solid", 0.2),
    "emphasis": ("emphasis", "", 1.0),
    "done": ("step", "solid", 0.1),
}
#: Which of two roles on one cell is drawn, the first of these.
PRECEDENCE: Final = ("wrong", "right", "emphasis", "done")

#: The highest a mark's name may be moved to miss the others on its row.
STOREYS: Final = 5


def array_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as rows of cells."""
    assert document.array is not None  # noqa: S101 - type narrowing only
    content = document.array
    page = Page(document, theme, measurer)
    unit = page.unit
    blocks = [page.block(cell, page.width, "body") for row in content.rows for cell in row.cells]
    widest = max((block.width for block in blocks), default=0.0)
    highest = max((block.height for block in blocks), default=0.0)
    side = max(CELL * unit, widest + 2 * CELL_PAD * unit)
    across = content.direction == "right"
    named = [
        page.block(row.text, page.width * 0.25, "body") if row.text else None
        for row in content.rows
    ]
    gutter = 0.0 if across else max((name.width for name in named if name), default=0.0)
    left = gutter + NAME_GAP * unit if gutter else 0.0
    top = 0.0
    names = [row.id or f"row:{index}" for index, row in enumerate(content.rows)]
    tall = max(CELL * unit, side if side < 1.3 * CELL * unit else 0.0)
    tall = max(tall, highest + CELL_PAD * unit)
    for index, row in enumerate(content.rows):
        item = Item.entry("row", row.id or index)
        if not across:
            top += _headroom(page, row, side)
        _cells(page, row, left, top, side, tall, content.indices, item)
        name = named[index]
        under = top + tall + (_index_height(page) if content.indices else 0.0)
        if name and across:
            page.write(
                name,
                left + side * len(row.cells) / 2,
                under + GAP * unit,
                up="top",
                level="body",
                item=item,
            )
        elif name:
            page.write(name, gutter, top + tall / 2, across="end", level="body", item=item)
        _marks(page, row, index, left, top, side)
        if index == len(content.rows) - 1:
            break
        joint = Item.edge(index, names[index], names[index + 1])
        if across:
            right = left + side * len(row.cells)
            words = page.block(row.then, page.width * 0.25) if row.then else None
            long = max(ARROW * unit, words.width if words else 0.0) + 2 * GAP * unit
            if content.arrows:
                y = top + tall / 2
                page.arrow([(right + GAP * unit, y), (right + long - GAP * unit, y)], item=joint)
                if words:
                    page.write(words, right + long / 2, y - GAP * unit, up="bottom", item=joint)
            left = right + long
            continue
        top = under
        if content.arrows:
            middle = left + side * min(len(row.cells), len(content.rows[index + 1].cells)) / 2
            start, end = top + GAP * unit, top + (GAP + ARROW) * unit
            page.arrow([(middle, start), (middle, end)], item=joint)
            if row.then:
                page.write(
                    row.then,
                    middle + NAME_GAP * unit,
                    (start + end) / 2,
                    across="start",
                    limit=page.width * 0.45,
                    item=joint,
                )
            top = end + GAP * unit
        else:
            top += ROW_GAP * unit
    return page.scene()


def _index_height(page: Page) -> float:
    return page.block("0", page.width).height + 2 * page.unit


def _cells(
    page: Page,
    row: ArrayRow,
    left: float,
    top: float,
    side: float,
    tall: float,
    indices: bool,
    item: Item,
) -> None:
    roles = [""] * len(row.cells)
    for role in reversed(PRECEDENCE):
        for mark in row.marks:
            if mark.role == role:
                roles[mark.at : mark.to + 1] = [role] * (mark.to + 1 - mark.at)
    # The plain cells first, so that a heavier outline is whole where they meet.
    for index in sorted(range(len(row.cells)), key=lambda i: (roles[i] != "", i)):
        outline, fill, share = FILLS.get(roles[index], ("step", "", 1.0))
        x = left + index * side
        page.add(
            Rect(
                outline,
                x=round(x, 3),
                y=round(top, 3),
                width=round(side, 3),
                height=round(tall, 3),
                fill=fill,
                fill_colour="currentColor" if fill == "solid" else "",
                fill_opacity=share,
            ),
            item=item,
        )
        words = f"**{row.cells[index]}**" if roles[index] == "wrong" else row.cells[index]
        if row.cells[index]:
            page.write(words, x + side / 2, top + tall / 2, level="body", item=item)
        if indices:
            page.write(str(index), x + side / 2, top + tall + 2 * page.unit, up="top", item=item)


def _storeys(page: Page, row: ArrayRow, side: float) -> list[int]:
    """How high each pointed mark's name goes, in storeys, so that none meets another."""
    air = 3 * page.unit
    placed: list[tuple[int, Box]] = []
    found: list[int] = []
    for mark in filter(_pointed, row.marks):
        block = page.block(mark.text, page.width * 0.25) if mark.text else None
        middle = (mark.at + mark.to + 1) / 2 * side
        half = (block.width / 2 if block else 0.0) + air / 2
        reach = max(half, (mark.to - mark.at + 1) * side / 2 if mark.to > mark.at else 0.0)
        for storey in range(STOREYS):
            # At its own storey the whole name; below it, the pointer's line.
            clash = any(
                (other == storey and middle - reach < box[2] and box[0] < middle + reach)
                or (other < storey and box[0] < middle < box[2])
                or (other > storey and middle - reach < (box[0] + box[2]) / 2 < middle + reach)
                for other, box in placed
            )
            if not clash:
                placed.append((storey, (middle - reach, 0.0, middle + reach, 0.0)))
                found.append(storey)
                break
        else:
            raise FitError(
                "the marks on one row are too many to name apart. Shorten their names, or "
                "mark fewer cells at once."
            )
    return found


def _pointed(mark: ArrayMark) -> bool:
    """Whether a mark has something over its cells: a name, or a bracket that is all it is."""
    return bool(mark.text) or mark.role == "point"


def _headroom(page: Page, row: ArrayRow, side: float) -> float:
    """What the marks over a row need above its cells."""
    named = [mark for mark in row.marks if _pointed(mark)]
    if not named:
        return 0.0
    line = page.block("0", page.width).height
    return (max(_storeys(page, row, side)) + 1) * (line + 2 * page.unit) + (
        POINTER + GAP
    ) * page.unit


def _marks(page: Page, row: ArrayRow, number: int, left: float, top: float, side: float) -> None:
    unit = page.unit
    line = page.block("0", page.width).height + 2 * unit
    pointed = [(i, mark) for i, mark in enumerate(row.marks) if _pointed(mark)]
    for (index, mark), storey in zip(pointed, _storeys(page, row, side), strict=True):
        item = Item.entry("mark", mark.id or f"{row.id or number}-mark-{index + 1}")
        x = left + (mark.at + mark.to + 1) / 2 * side
        tip = top - 2 * unit
        if mark.to > mark.at:
            first, last = left + mark.at * side + 2 * unit, left + (mark.to + 1) * side - 2 * unit
            bar = tip - BRACKET * unit - storey * line
            page.add(
                Path("flow", points=((first, tip), (first, bar), (last, bar), (last, tip))),
                item=item,
            )
            if mark.text:
                page.write(mark.text, x, bar - 2 * unit, up="bottom", item=item)
        else:
            tail = tip - POINTER * unit - storey * line
            page.arrow([(x, tail), (x, tip)], item=item)
            page.write(mark.text, x, tail - unit, up="bottom", item=item)
