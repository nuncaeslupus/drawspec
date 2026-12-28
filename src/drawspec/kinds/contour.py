"""The `contour` kind: a surface seen from above as level curves, and ways down it.

The figure every course on optimisation draws: the ellipses of a bowl and the zigzag of
gradient descent. The surface is named, not given as data, and **each path is computed**:
from the side it starts on, `x - rate * gradient` step by step, with `momentum` if asked,
so a rate that zigzags in the figure is one that zigzags. A `rate` is a share of the one
at which the steps stop settling, so it means the same on every surface.

The level curves are one item, the lowest point another, then every step of a path is an
item of its own, `<path>-1`, `<path>-2`, …: revealed in order, the descent is walked.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterator
from typing import Final

from drawspec.errors import FitError
from drawspec.kinds.plotting import Page, Point, rounded
from drawspec.scene import Ellipse, Item, Path, Scene, TextRun
from drawspec.schema import Document
from drawspec.schema._maths import Contour, Descent
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme

#: The surface's window: this far from its middle, across and up.
ACROSS: Final = 1.6
UP: Final = 1.0
#: The most of the width the window takes, so its height stays a figure's.
WINDOW_SHARE: Final = 0.72

#: Cells the level curves are traced on, across and up.
CELLS: Final = (128, 80)

#: Lengths in units.
DOT: Final = 2.6
GAP: Final = 6.0

#: A path has arrived when a step moves it less than this share of the window.
ARRIVED: Final = 0.006

#: The line and the fill of each path's dots, in turn.
PATH_LOOKS: Final = (("strong", True), ("flow", False), ("weak", True))

SIDES: Final = {
    "left": (-1, 0),
    "upper left": (-1, 1),
    "top": (0, 1),
    "upper right": (1, 1),
    "right": (1, 0),
    "lower right": (1, -1),
    "bottom": (0, -1),
    "lower left": (-1, -1),
}


class Surface:
    """A named surface: its height, its gradient, its curvature and its lowest points."""

    def __init__(self, content: Contour) -> None:
        self.kind = content.surface
        turn = math.radians(content.tilt)
        self.cos, self.sin = math.cos(turn), math.sin(turn)
        self.steep = content.stretch**2
        """How much more a bowl curves across its valley than along it."""

    def height(self, x: float, y: float) -> float:
        if self.kind == "saddle":
            return x * x - y * y * 2.2
        if self.kind == "two-basins":
            return (x * x - 1) ** 2 + 1.6 * y * y + 0.25 * x
        u, v = self.cos * x + self.sin * y, self.cos * y - self.sin * x
        return u * u + self.steep * v * v

    def gradient(self, x: float, y: float) -> Point:
        if self.kind == "saddle":
            return 2 * x, -4.4 * y
        if self.kind == "two-basins":
            return 4 * x * (x * x - 1) + 0.25, 3.2 * y
        u, v = self.cos * x + self.sin * y, self.cos * y - self.sin * x
        a, b = 2 * u, 2 * self.steep * v
        return self.cos * a - self.sin * b, self.sin * a + self.cos * b

    @property
    def settles(self) -> float:
        """The step size at which descent stops settling: two over the curvature."""
        curvature = {"saddle": 4.4, "two-basins": 14.0}.get(self.kind, 2 * self.steep)
        return 2 / curvature

    @property
    def lowest(self) -> Point | None:
        if self.kind == "saddle":
            return None
        if self.kind == "bowl":
            return 0.0, 0.0
        x: float = -1.0
        for _ in range(20):  # Newton's method on the slope along y = 0
            x -= (4 * x * (x * x - 1) + 0.25) / (12 * x * x - 4)
        return x, 0.0

    def start(self, side: str) -> Point:
        """Where a path from `side` begins, just inside the window or the outer curve."""
        dx, dy = map(float, SIDES[side])
        if self.kind == "saddle" and dy == 0:
            dy = 0.04  # on the ridge itself nothing falls off it
        x, y = dx * ACROSS * 0.86, dy * UP * 0.86
        if self.kind == "bowl":
            shrink = min(1.0, math.sqrt(self.rim() / self.height(x, y)))
            return x * shrink, y * shrink
        return x, y

    def rim(self) -> float:
        """The height of a bowl's largest level curve that the window holds whole."""
        # A tilted ellipse u²+k v² = h reaches √(h (c² + s²/k)) across, and likewise up.
        across = self.cos**2 + self.sin**2 / self.steep
        up = self.sin**2 + self.cos**2 / self.steep
        return min((ACROSS * 0.97) ** 2 / across, (UP * 0.97) ** 2 / up)

    def levels(self, count: int) -> list[float]:
        """The heights drawn: evenly spread on the page, lowest first."""
        if self.kind == "bowl":
            return [self.rim() * ((i + 1) / count) ** 2 for i in range(count)]
        low, high = (-2.0, 2.3) if self.kind == "saddle" else (-0.25, 2.6)
        if self.kind == "saddle":
            return [low + (high - low) * (i + 0.5) / count for i in range(count)]
        return [low + (high - low) * ((i + 0.6) / count) ** 1.6 for i in range(count)]


def descend(surface: Surface, path: Descent) -> list[Point]:
    """The points of one path, its start first."""
    x, y = surface.start(path.start)
    points = [(x, y)]
    vx = vy = 0.0
    rate = path.rate * surface.settles
    for _ in range(path.steps):
        gx, gy = surface.gradient(x, y)
        vx, vy = path.momentum * vx - rate * gx, path.momentum * vy - rate * gy
        x, y = x + vx, y + vy
        if abs(x) > ACROSS or abs(y) > UP:
            break  # off the window: a saddle lets it fall away
        points.append((x, y))
        if math.hypot(vx, vy) < ARRIVED * 2 * ACROSS:
            break
    return points


def trace(surface: Surface, level: float, grid: list[list[float]]) -> list[list[Point]]:
    """The curves where the surface is `level` high, by marching squares."""
    wide, tall = CELLS

    def where(i: int, j: int) -> Point:
        return -ACROSS + 2 * ACROSS * i / wide, -UP + 2 * UP * j / tall

    def crossing(first: tuple[int, int], second: tuple[int, int]) -> Point:
        a, b = grid[first[1]][first[0]], grid[second[1]][second[0]]
        t = (level - a) / (b - a)
        (x0, y0), (x1, y1) = where(*first), where(*second)
        return x0 + t * (x1 - x0), y0 + t * (y1 - y0)

    Edge = tuple[tuple[int, int], tuple[int, int]]
    joined: dict[Edge, list[Edge]] = {}
    for j in range(tall):
        for i in range(wide):
            ring = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            above = [grid[q][p] > level for p, q in ring]
            if all(above) or not any(above):
                continue
            cut: list[Edge] = []
            for k in range(4):
                a, b = ring[k], ring[(k + 1) % 4]
                if above[k] != above[(k + 1) % 4]:
                    cut.append((min(a, b), max(a, b)))
            for one, other in zip(cut[::2], cut[1::2], strict=True):
                joined.setdefault(one, []).append(other)
                joined.setdefault(other, []).append(one)
    curves: list[list[Point]] = []
    waiting = dict.fromkeys(sorted(joined, key=lambda edge: (len(joined[edge]), edge)))
    while waiting:
        here = next(iter(waiting))
        first, chain = here, [here]
        del waiting[here]
        while True:
            onward = [edge for edge in joined[here] if edge in waiting]
            if not onward:
                break
            here = onward[0]
            del waiting[here]
            chain.append(here)
        if len(chain) > 2 and first in joined[here]:
            chain.append(first)
        curves.append([crossing(*edge) for edge in chain])
    return curves


def contour_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as level curves with its descents over them."""
    assert document.contour is not None  # noqa: S101 - type narrowing only
    content = document.contour
    page = Page(document, theme, measurer)
    unit = page.unit
    surface = Surface(content)
    scale = page.width * WINDOW_SHARE / (2 * ACROSS)

    def at(point: Point) -> Point:
        return point[0] * scale, -point[1] * scale

    grid = [
        [
            surface.height(-ACROSS + 2 * ACROSS * i / CELLS[0], -UP + 2 * UP * j / CELLS[1])
            for i in range(CELLS[0] + 1)
        ]
        for j in range(CELLS[1] + 1)
    ]
    levels = Item.entry("levels", "levels")
    low = high = 0.0
    for level in surface.levels(content.levels):
        for curve in trace(surface, level, grid):
            points = rounded(at(p) for p in curve)
            page.add(Path("link", points=points), item=levels)
            low, high = max(low, *(y for _, y in points)), min(high, *(y for _, y in points))

    walks = [[at(point) for point in descend(surface, path)] for path in content.paths]
    for walk in walks:
        page.keep_off(walk)
    lowest = surface.lowest
    if lowest is not None:
        x, y = at(lowest)
        r = DOT * 1.5 * unit
        item = Item.entry("minimum", "minimum")
        page.add(
            Ellipse("step", cx=x, cy=y, rx=r, ry=r, fill="solid", fill_colour="currentColor"),
            item=item,
        )
        page.words.append((x - r, y - r, x + r, y + r))
        if content.minimum:
            _noted(page, content.minimum, (x, y), item)
    for index, (path, walk) in enumerate(zip(content.paths, walks, strict=True)):
        _walked(page, path, walk, index)
    _axes(page, content, scale, high, low)
    return page.scene()


def _walked(page: Page, path: Descent, walk: list[Point], index: int) -> None:
    role, solid = PATH_LOOKS[index % len(PATH_LOOKS)]
    name = path.id or f"path-{index + 1}"
    r = DOT * page.unit
    points = rounded(walk)
    start = Item.entry("path", name)

    def dot(at: Point, size: float) -> Ellipse:
        colour = "currentColor" if solid else "canvas"
        if solid:
            return Ellipse(
                "step", cx=at[0], cy=at[1], rx=size, ry=size, fill="solid", fill_colour=colour
            )
        return Ellipse("step", cx=at[0], cy=at[1], rx=size, ry=size)

    page.add(dot(points[0], r * 1.4), item=start)
    if path.text:
        _noted(page, path.text, points[0], start, r * 1.4)
    for step, (here, there) in enumerate(itertools.pairwise(points), start=1):
        item = Item.entry("step", f"{name}-{step}")
        ends = (here, there) if solid else _short(here, there, r * 1.4 if step == 1 else r, r)
        if ends:
            page.add(Path("flow" if role == "weak" else role, points=rounded(ends)), item=item)
        page.add(dot(there, r), item=item)


def _short(here: Point, there: Point, first: float, last: float) -> tuple[Point, Point] | None:
    """The line from one hollow dot's rim to the next's; None when the dots touch."""
    length = math.dist(here, there)
    if length <= first + last + 0.5:
        return None
    ux, uy = (there[0] - here[0]) / length, (there[1] - here[1]) / length
    return (
        (here[0] + ux * first, here[1] + uy * first),
        (there[0] - ux * last, there[1] - uy * last),
    )


def _noted(page: Page, words: str, dot: Point, item: Item, r: float = 0.0) -> None:
    """A name outside the curves, on a thin leader to its dot.

    Written over them it would have a line through every word, so it stands beside the
    window, level with its dot or as near as the other names let it.
    """
    unit = page.unit
    edge = page.width * WINDOW_SHARE / 2 + GAP * unit
    block = page.block(words, page.width * (1 - WINDOW_SHARE) / 2 - GAP * unit, "body")

    def places() -> Iterator[tuple[float, float, str]]:
        nearer = 1 if dot[0] >= 0 else -1
        for shift in range(24):
            for side in (nearer, -nearer):
                for sign in (1, -1):
                    yield side * edge, dot[1] + sign * shift * 8 * unit, side_name(side)

    def side_name(side: int) -> str:
        return "start" if side > 0 else "end"

    for x, y, across in places():
        box_left = x if across == "start" else x - block.width
        box = (box_left, y - block.height / 2, box_left + block.width, y + block.height / 2)
        if page.clear(box):
            near = x - math.copysign(2 * unit, x)
            length = math.dist((near, y), dot) or 1.0
            foot = (dot[0] + (near - dot[0]) / length * r, dot[1] + (y - dot[1]) / length * r)
            page.add(Path("aside", points=rounded([(near, y), foot])), item=item)
            page.write(block, x, y, across=across, level="body", item=item)
            return
    raise FitError(f"the name {words!r} finds no clear place beside the surface. Shorten it.")


def _axes(page: Page, content: Contour, scale: float, top: float, low: float) -> None:
    if not (content.across or content.up):
        return
    unit = page.unit
    theme = page.theme
    left, bottom = -ACROSS * scale, low + GAP * unit
    page.add(
        Path("flow", points=rounded([(left, top), (left, bottom)])),
        Path("flow", points=rounded([(left, bottom), (ACROSS * scale, bottom)])),
    )
    if content.across:
        page.write(content.across, 0.0, bottom + GAP * unit, up="top", level="body")
    if content.up:
        line = page.measurer.measure("0", theme.font.default, theme.scale["body"])
        taken = min([left, *(box[0] for box in page.words)])
        x = taken - GAP * unit
        page.add(
            TextRun(
                "step",
                x=round(x - line.descent, 3),
                y=round((top + low) / 2, 3),
                text=content.up,
                font=theme.font.default,
                anchor="middle",
                rotate=-90,
            )
        )
        page.words.append((x - line.height, top, x, low))
