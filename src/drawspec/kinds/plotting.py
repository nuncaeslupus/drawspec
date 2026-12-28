"""What the maths kinds draw with: a page that keeps track of what is on it.

Each of those kinds computes its figure and then writes a few names on it, and a name
has to miss every line. `Page` collects the primitives in any coordinates, remembers the
boxes of the words and the lines they must keep off, finds a clear place among the ones
a kind offers, and frames the result at the origin.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from itertools import groupby, pairwise
from typing import Final

from drawspec.charts import _segment_meets_box
from drawspec.errors import FitError
from drawspec.routing import Route, edge_primitives
from drawspec.scene import (
    Item,
    Primitive,
    Scene,
    TextLine,
    TextRun,
    TextSpan,
    extents,
    moved,
    tagged,
)
from drawspec.schema import Document
from drawspec.text.measure import TextMeasurer
from drawspec.text.wrap import TextBlock, wrap
from drawspec.theme import Theme

Point = tuple[float, float]
Box = tuple[float, float, float, float]

#: The least air between a name and a line it is not on, or another name, in units.
AIR: Final = 2.5

#: The roles lines are told apart by, heaviest contrast first, before their names are read.
LINE_ROLES: Final = ("flow", "strong", "aside", "link", "weak")


def canvas_width(document: Document, theme: Theme) -> float:
    return document.width if document.width else theme.canvas.width


def rounded(points: Iterable[Point]) -> tuple[Point, ...]:
    """Points to a thousandth, so two machines' last bits draw the same picture."""
    return tuple((round(x, 3) + 0.0, round(y, 3) + 0.0) for x, y in points)


class Page:
    """The primitives of one drawing, and where its words and lines are."""

    def __init__(self, document: Document, theme: Theme, measurer: TextMeasurer) -> None:
        self.document = document
        self.theme = theme
        self.measurer = measurer
        self.unit = theme.scale["body"] / 11
        self.width = canvas_width(document, theme)
        self.primitives: list[Primitive] = []
        self.words: list[Box] = []
        self.lines: list[tuple[Point, ...]] = []

    def add(self, *primitives: Primitive, item: Item | None = None) -> None:
        self.primitives.extend(tagged(primitives, item))

    def keep_off(self, points: Sequence[Point]) -> None:
        """Make every name placed from now on miss this line."""
        self.lines.append(tuple(points))

    def arrow(self, points: Sequence[Point], role: str = "flow", item: Item | None = None) -> None:
        # A last run of no length has no direction, and its head would be a dot.
        line = [point for point, _ in groupby(rounded(points))]
        if len(line) < 2:
            return
        self.add(*edge_primitives(Route("", "", role, tuple(line)), self.theme), item=item)
        self.keep_off(line)

    def block(self, text: str, limit: float, level: str = "label") -> TextBlock:
        return wrap(text, limit, self.measurer, theme=self.theme, level=level)

    def write(
        self,
        text: str | TextBlock,
        x: float,
        y: float,
        *,
        across: str = "middle",
        up: str = "middle",
        level: str = "label",
        limit: float = 0.0,
        role: str = "step",
        item: Item | None = None,
    ) -> Box:
        """Write `text` with (x, y) at its `across` (`start`, `middle`, `end`) and `up`
        (`top`, `middle`, `bottom`), and return its box."""
        block = self.block(text, limit or self.width, level) if isinstance(text, str) else text
        box = _box(block, x, y, across, up)
        for index, line in enumerate(block.lines):
            spans = tuple(
                TextSpan(text=span.text, font=span.font, weight=span.weight)
                for span in line.spans
                if span.text
            )
            if spans:
                self.add(
                    TextLine(
                        role,
                        x=round(x, 3),
                        y=round(box[1] + block.baseline(index), 3),
                        spans=spans,
                        level=level,
                        anchor=across,
                    ),
                    item=item,
                )
        self.words.append(box)
        return box

    def upright(self, text: str, right: float, middle: float, room: float) -> None:
        """Write an axis's name reading upwards, its box ending at `right`.

        Raises:
            FitError: it is longer than `room`, the height of what it names.
        """
        font, size = self.theme.font.default, self.theme.scale["body"]
        line = self.measurer.measure(text, font, size)
        if line.width > room:
            raise FitError(
                f"the name {text!r} is {line.width:.0f} long and its axis {room:.0f} high. "
                f"Shorten it, or give the document more `width`."
            )
        self.add(
            TextRun(
                "step",
                x=round(right - line.descent, 3),
                y=round(middle, 3),
                text=text,
                font=font,
                anchor="middle",
                rotate=-90,
            )
        )
        half = line.width / 2
        self.words.append((right - line.height, middle - half, right, middle + half))

    def clear(self, box: Box, air: float = AIR) -> bool:
        """Whether nothing drawn so far comes within `air` units of `box`."""
        gap = air * self.unit
        wide = (box[0] - gap, box[1] - gap, box[2] + gap, box[3] + gap)
        if any(
            wide[0] < other[2] and other[0] < wide[2] and wide[1] < other[3] and other[1] < wide[3]
            for other in self.words
        ):
            return False
        return not any(
            _segment_meets_box(first, second, wide)
            for line in self.lines
            for first, second in pairwise(line)
        )

    def place(
        self,
        text: str,
        places: Iterable[tuple[float, float, str, str]],
        what: str,
        *,
        level: str = "label",
        limit: float = 0.0,
        item: Item | None = None,
    ) -> tuple[Box, Point]:
        """Write `text` at the first of `places` (x, y, across, up) clear of everything.

        Raises:
            FitError: none is; `what` names the words in the refusal.
        """
        block = self.block(text, limit or self.width * 0.3, level)
        for x, y, across, up in places:
            if self.clear(_box(block, x, y, across, up)):
                box = self.write(block, x, y, across=across, up=up, level=level, item=item)
                return box, (x, y)
        raise FitError(
            f"{what} finds no place clear of the lines around it. Shorten it, or give the "
            f"document more `width`."
        )

    def scene(self) -> Scene:
        """Everything drawn, framed at the origin.

        Raises:
            FitError: it is wider than the canvas.
        """
        left, top, right, bottom = extents(self.primitives)
        left = min([left, *(box[0] for box in self.words)])
        top = min([top, *(box[1] for box in self.words)])
        right = max([right, *(box[2] for box in self.words)])
        bottom = max([bottom, *(box[3] for box in self.words)])
        if right - left > self.width + 0.5:
            raise FitError(
                f"this {self.document.kind} needs {right - left:.0f} across and the canvas is "
                f"{self.width:.0f}. Shorten the longest names, or give the document more `width`."
            )
        return Scene(
            width=right - left,
            height=bottom - top,
            primitives=tuple(moved(primitive, -left, -top) for primitive in self.primitives),
            title=self.document.title,
            description=self.document.description,
        )


def _box(block: TextBlock, x: float, y: float, across: str, up: str) -> Box:
    left = x - {"start": 0.0, "middle": 0.5, "end": 1.0}[across] * block.width
    top = y - {"top": 0.0, "middle": 0.5, "bottom": 1.0}[up] * block.height
    return (left, top, left + block.width, top + block.height)


def pushed_apart(wanted: Sequence[float], heights: Sequence[float], gap: float) -> list[float]:
    """Centres as near `wanted` as they can be with `gap` between neighbours, order kept."""
    order = sorted(range(len(wanted)), key=lambda index: (wanted[index], index))
    groups: list[tuple[list[int], float]] = []
    for index in order:
        members, centre = [index], wanted[index]
        while groups:
            above, middle = groups[-1]
            need = (_tall(above, heights, gap) + _tall(members, heights, gap)) / 2 + gap
            if centre - middle >= need:
                break
            groups.pop()
            joined = above + members
            offsets = _offsets(joined, heights, gap)
            centre = sum(wanted[i] - o for i, o in zip(joined, offsets, strict=True)) / len(joined)
            members = joined
        groups.append((members, centre))
    placed = [0.0] * len(wanted)
    for members, centre in groups:
        for index, offset in zip(members, _offsets(members, heights, gap), strict=True):
            placed[index] = centre + offset
    return placed


def _tall(members: Sequence[int], heights: Sequence[float], gap: float) -> float:
    return sum(heights[i] for i in members) + gap * (len(members) - 1)


def _offsets(members: Sequence[int], heights: Sequence[float], gap: float) -> list[float]:
    at = -_tall(members, heights, gap) / 2
    found: list[float] = []
    for index in members:
        found.append(at + heights[index] / 2)
        at += heights[index] + gap
    return found
