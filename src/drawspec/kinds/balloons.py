"""The `balloons` kind: comic balloons in reading order, with tails to named speakers.

A layout family of its own. Nothing here is searched for except the one thing that
cannot be arithmetic, which is keeping tails apart; every other decision is made
from the order written:

**The text decides the size.** Each balloon's text is wrapped at several widths and
the narrowest outline that holds every line wins, for the proportions `aspect` asks
for (a wide balloon is about 1.9 to 1, a round one 1.25, a tall one 0.85). The outline
is a superellipse whose exponent comes from the document's `roundness`: 1 is an
ellipse, 0 a rectangle with small corners. A line's corners, not the block's, have to
lie inside it, so the short top and bottom lines of an oval take a smaller oval.

**The types are told by the outline.** `thought` scallops the same shape into a
cloud and trails three shrinking circles; `shout` is a burst of irregular spikes;
`radio` a uniform zigzag with a lightning tail; `weak` a wavy outline with a wavy
tail; `whisper` is a speech balloon in a dashed line; `caption` a rectangle.

**Reading order is the order written.** Each balloon is one row lower than the one
before, in its speaker's column; a balloon is slid sideways, the least it takes, to
clear the tails that came before it, so that no two tails cross and none runs through
a balloon. The speakers stand on the base line at the bottom, each tail aimed at the
speaker and stopped 55 % of the way there.

**One outline.** A tail is spliced into its balloon's outline, so that a balloon and
its tail are one stroke and the stroke has no seam; so is the short neck of two
`joined` balloons. A balloon `butted` against the frame is clipped flat on that side.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Final

from drawspec.charts import FURNITURE_ROLE
from drawspec.errors import FitError
from drawspec.kinds.sequence import FIGURE_HEIGHT, stick_figure
from drawspec.kinds.treemap import bold
from drawspec.scene import (
    Ellipse,
    Item,
    Polygon,
    Primitive,
    Scene,
    TextLine,
    TextSpan,
    tag_since,
)
from drawspec.schema import Balloon, Document
from drawspec.text.measure import TextMeasurer
from drawspec.text.wrap import TextBlock, wrap
from drawspec.textgrid import (
    caption_lines,
    cells,
    finished,
    label_lines,
    spelt,
    words_fit,
    wrapped,
)
from drawspec.theme import Theme

Point = tuple[float, float]
Box = tuple[float, float, float, float]

#: How far from a balloon to its speaker a tail reaches: about half to three fifths
#: [CBG], so a tail points the way and does not touch.
TAIL_SHARE: Final = 0.55

#: The longest a tail is drawn, in balloon heights: a tail 55 % of the way down a tall
#: staircase would be a needle, so it stops here when that is shorter.
TAIL_LONGEST: Final = 1.1

#: Daylight kept between a balloon and anything else's line. A balloon either
#: overlaps nothing or clears it by this much; nothing just touches.
CLEAR: Final = 7.0

#: The text size of each `size`, as the theme's type levels.
LEVELS: Final = {"small": "label", "normal": "body", "large": "heading"}

#: The proportions each `aspect` is fitted to: balloon width over height.
ASPECTS: Final = {"wide": 1.9, "round": 1.25, "tall": 0.85}

#: The room between the text and the outline, in type sizes, by `padding`.
PADDINGS: Final = {"tight": 0.35, "normal": 0.7, "loose": 1.15}

#: The `roundness` of each `style`, and the tail's half width at its base, in type sizes.
STYLE_ROUNDNESS: Final = {"oval": 1.0, "tintin": 0.3}
STYLE_TAIL: Final = {"oval": 0.62, "tintin": 0.26}

#: The widest a balloon may be, as a share of the drawing: past it the text is wrapped
#: narrower, taller, rather than spread across the page.
WIDEST: Final = 0.62

#: The gap between rows, between joined balloons (the neck), and from the last row to
#: the speakers, in type sizes.
ROW_GAP: Final = 1.3
NECK_GAP: Final = 0.8
BASE_GAP: Final = 3.4

#: The room round the drawing inside a frame, and the cut of a butted balloon as a share
#: of its half size.
FRAME_PAD: Final = 8.0
BUTT_CUT: Final = 0.16

#: The wrap widths tried, as shares of the unbroken line.
FRACTIONS: Final = (1.0, 0.82, 0.68, 0.58, 0.5, 0.43, 0.37, 0.32, 0.27, 0.23, 0.2)

#: Stick figures are drawn this many units to a unit of the type size over eleven.
FIGURE_UNIT: Final = 1.15

#: What is said in italics unless the author says otherwise [CBG].
ITALIC_TYPES: Final = ("thought", "radio", "caption")

_ITALIC: Final = re.compile(r"(?<![*\w])\*([^*\s](?:[^*]*[^*\s])?)\*(?![*\w])")
_CODE: Final = re.compile(r"(`[^`]+`)")


# --------------------------------------------------------------------------
# The result
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PlacedBalloon:
    """One balloon as drawn, in final coordinates, for the tests and the scene."""

    index: int
    kind: str
    centre: Point
    box: Box
    """The outline's bounding box (a butted balloon's after the cut)."""

    outline: tuple[Point, ...]
    text_box: Box
    lines: tuple[str, ...]
    tail: tuple[Point, Point] | None = None
    """Where the tail leaves the outline and where it stops, or None."""

    circles: tuple[tuple[float, float, float], ...] = ()
    """A thought's trail: centre and radius of each circle, nearest the balloon first."""

    target: Point | None = None
    """The point the tail aims at: the speaker's head, or the edge a voice comes from."""


@dataclass(frozen=True)
class BalloonsDrawing:
    """The finished geometry, in final coordinates, for the tests and the scene."""

    scene: Scene
    balloons: tuple[PlacedBalloon, ...] = ()
    speakers: tuple[tuple[str, Point], ...] = ()
    """Each speaker's id and the point a tail aims at."""

    framed: bool = False
    texts: tuple[Box, ...] = field(default=())
    """Every piece of text placed, for the tests that nothing overlaps."""


def balloons_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as comic balloons."""
    return balloons_drawing(document, theme, measurer).scene


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------


def _dist(p: Point, q: Point) -> float:
    return math.hypot(q[0] - p[0], q[1] - p[1])


def _lerp(p: Point, q: Point, t: float) -> Point:
    return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def segment_distance(p: Point, q: Point, r: Point, s: Point) -> float:
    """The least distance between segment `pq` and segment `rs`; zero when they cross."""
    d1, d2 = _cross(p, q, r), _cross(p, q, s)
    d3, d4 = _cross(r, s, p), _cross(r, s, q)
    if d1 * d2 < 0 and d3 * d4 < 0:
        return 0.0
    return min(
        _point_segment(p, r, s),
        _point_segment(q, r, s),
        _point_segment(r, p, q),
        _point_segment(s, p, q),
    )


def _point_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = (
        0.0
        if not length
        else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length))
    )
    return _dist(p, (a[0] + t * dx, a[1] + t * dy))


def segment_box_distance(p: Point, q: Point, box: Box) -> float:
    """The least distance between segment `pq` and a box; zero when they meet."""
    left, top, right, bottom = box
    inside = [left <= x <= right and top <= y <= bottom for x, y in (p, q)]
    if any(inside):
        return 0.0
    corners = ((left, top), (right, top), (right, bottom), (left, bottom))
    return min(segment_distance(p, q, corners[i], corners[(i + 1) % 4]) for i in range(4))


def point_in_polygon(point: Point, polygon: tuple[Point, ...]) -> bool:
    """Whether `point` is inside `polygon` (even-odd)."""
    x, y = point
    inside = False
    for index, (x1, y1) in enumerate(polygon):
        x2, y2 = polygon[(index + 1) % len(polygon)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def segments_cross(p: Point, q: Point, r: Point, s: Point) -> bool:
    """Whether two segments properly cross."""
    return segment_distance(p, q, r, s) == 0.0


# Outlines are lists of (angle, point) about a centre at the origin, sorted by the
# angle from 0 to 2 pi, y down: so an angle runs clockwise on the page, 0 to the right,
# a quarter turn straight down.

Vertex = tuple[float, Point]
TAU: Final = 2 * math.pi


# Transcendental results are rounded to 12 places so that every platform's libm gives
# the same digits: CPython and Pyodide (wasm) differ in the last bit of sin, cos, atan2
# and a fractional power, and a balloon's wave count and wrap choice follow from them.
def _sin(x: float) -> float:
    return round(math.sin(x), 12)


def _cos(x: float) -> float:
    return round(math.cos(x), 12)


def _atan2(y: float, x: float) -> float:
    return round(math.atan2(y, x), 12)


def _pow(x: float, y: float) -> float:
    return round(float(x**y), 12)


def _vertices(points: list[Point]) -> list[Vertex]:
    """`points`, generated clockwise from the right, with their angles made non-decreasing.

    A spike or a tooth stands off the curve along its normal, which can turn its own
    angle about the centre back a little; the angle is only a way to find a place on
    the outline, so it is held to the order the points were made in.
    """
    out: list[Vertex] = []
    floor = -1e-6
    for x, y in points:
        angle = _atan2(y, x) % TAU
        if out and angle < floor and floor - angle > math.pi:
            angle = angle  # wrapped past the start: the first turn is complete
        angle = max(angle, floor + 1e-6)
        out.append((angle, (x, y)))
        floor = angle
    return [(min(angle, TAU - 1e-6), point) for angle, point in out]


def _superellipse(a: float, b: float, n: float, count: int = 192) -> list[Point]:
    """The curve |x/a|^n + |y/b|^n = 1, clockwise from the right-hand point."""
    points = []
    for step in range(count):
        t = TAU * step / count
        c, s = _cos(t), _sin(t)
        points.append(
            (
                a * math.copysign(_pow(abs(c), 2 / n), c),
                b * math.copysign(_pow(abs(s), 2 / n), s),
            )
        )
    return points


def _resample(points: list[Point], spacing: float, even: bool = False) -> list[tuple[Point, Point]]:
    """Points `spacing` apart along a closed curve, each with the outward unit normal."""
    count = len(points)
    lengths = [_dist(points[i], points[(i + 1) % count]) for i in range(count)]
    total = sum(lengths)
    steps = max(8, round(total / spacing))
    if even and steps % 2:
        steps += 1
    out: list[tuple[Point, Point]] = []
    index, walked = 0, 0.0
    for step in range(steps):
        target = total * step / steps
        while walked + lengths[index] < target:
            walked += lengths[index]
            index = (index + 1) % count
        t = (target - walked) / lengths[index] if lengths[index] else 0.0
        p = _lerp(points[index], points[(index + 1) % count], t)
        a, b = points[index], points[(index + 1) % count]
        dx, dy = b[0] - a[0], b[1] - a[1]
        norm = math.hypot(dx, dy) or 1.0
        out.append((p, (dy / norm, -dx / norm)))
    return out


def _hit(outline: list[Vertex], theta: float) -> Point:
    """Where the ray from the centre at `theta` leaves `outline`."""
    angles = [angle for angle, _ in outline]
    theta %= TAU
    after = bisect_right(angles, theta) % len(outline)
    p, q = outline[after - 1][1], outline[after][1]
    dx, dy = _cos(theta), _sin(theta)
    ex, ey = q[0] - p[0], q[1] - p[1]
    denominator = ex * dy - ey * dx
    if abs(denominator) < 1e-9:
        return p
    s = -(p[0] * dy - p[1] * dx) / denominator
    s = max(0.0, min(1.0, s))
    return (p[0] + s * ex, p[1] + s * ey)


def _radius(outline: list[Vertex], theta: float) -> float:
    x, y = _hit(outline, theta)
    return math.hypot(x, y)


def _cut(
    outline: list[Vertex], theta: float, half: float, inserted: list[Point] | None = None
) -> list[Vertex]:
    """`outline` with the stretch from `theta - half` to `theta + half` taken out and
    `inserted` (a path from the first end to the second, ends included) put in its place.

    With nothing inserted the two ends are kept, so the outline is open between them.
    """
    start = (theta - half) % TAU
    first, second = _hit(outline, theta - half), _hit(outline, theta + half)
    kept = [v for v in outline if (v[0] - start) % TAU > 2 * half]
    path = inserted if inserted is not None else [first, second]
    if len(path) < 2:
        path = [first, second]
    path = [first, *path[1:-1], second]
    added = [((start + 2 * half * i / (len(path) - 1)) % TAU, p) for i, p in enumerate(path)]
    return sorted([*kept, *added], key=lambda v: v[0])


def _arc(outline: list[Vertex], start: float, end: float) -> list[Point]:
    """The points from the vertex at angle `start` round, clockwise, to the one at `end`."""
    start, end = start % TAU, end % TAU
    span = (end - start) % TAU
    chosen = [v for v in outline if (v[0] - start + 1e-9) % TAU <= span + 2e-9]
    chosen.sort(key=lambda v: (v[0] - start + 1e-9) % TAU)
    return [p for _, p in chosen]


# --------------------------------------------------------------------------
# Words
# --------------------------------------------------------------------------


def _upper(text: str) -> str:
    return "".join(piece if piece.startswith("`") else piece.upper() for piece in _CODE.split(text))


def _plain_italics(text: str) -> str:
    return "".join(
        piece if piece.startswith("`") else _ITALIC.sub(r"\1", piece) for piece in _CODE.split(text)
    )


def _said(balloon: Balloon, case: str) -> str:
    """The words as set: capitals when asked, a shout in bold throughout."""
    text = _upper(balloon.text) if case == "upper" else balloon.text
    if balloon.type == "shout":
        text = bold(_plain_italics(text))
    return text


def _blocks(
    text: str, cap: float, measurer: TextMeasurer, theme: Theme, level: str
) -> list[TextBlock]:
    """The text wrapped at several widths, each distinct way once, none wider than `cap`."""
    full = wrap(text, 1e5, measurer, theme=theme, level=level, lead=False, italic=True)
    blocks: list[TextBlock] = []
    seen: set[tuple[str, ...]] = set()
    for share in FRACTIONS:
        try:
            block = wrap(
                text,
                max(1.0, min(full.width * share, cap)),
                measurer,
                theme=theme,
                level=level,
                lead=False,
                italic=True,
            )
        except FitError:
            continue
        key = tuple(line.text for line in block.lines)
        if key not in seen:
            seen.add(key)
            blocks.append(block)
    if not blocks:
        wrap(text, cap, measurer, theme=theme, level=level, lead=False, italic=True)
    return blocks


def _fit(block: TextBlock, n: float, ratio: float, pad: float) -> tuple[float, float]:
    """The semi-axes of the smallest `ratio`-shaped superellipse holding every line.

    A line's far corners are what must lie inside it, not the block's: so a short top
    and bottom line take a smaller oval than a full block would.
    """
    height = len(block.lines) * block.advance
    least = 0.0
    for index, line in enumerate(block.lines):
        top = -height / 2 + index * block.advance
        x = line.width / 2 + pad
        y = max(abs(top), abs(top + block.advance)) + pad
        least = max(least, _pow(_pow(x / ratio, n) + _pow(y, n), 1 / n))
    return ratio * least, least


# --------------------------------------------------------------------------
# One balloon, before it is placed
# --------------------------------------------------------------------------


@dataclass
class _Shape:
    """A balloon sized from its text: the outline's measures, but no place yet."""

    index: int
    balloon: Balloon
    level: str
    size: float
    block: TextBlock
    a: float
    b: float
    n: float
    reach: float
    """How far the outline's spikes or waves stand out beyond the semi-axes."""

    label: TextBlock | None = None
    label_gap: float = 0.0

    @property
    def half_w(self) -> float:
        return self.a + self.reach

    @property
    def half_h(self) -> float:
        return self.b + self.reach


def _reach(kind: str, size: float) -> float:
    return {
        "shout": size * 1.9,
        "radio": size * 0.55,
        "weak": size * 0.22,
        "thought": size * 0.5,
    }.get(kind, 0.0)


def _shape(
    index: int,
    balloon: Balloon,
    document: Document,
    width: float,
    theme: Theme,
    measurer: TextMeasurer,
) -> _Shape:
    level = LEVELS[balloon.size]
    size = theme.scale[level]
    pad = PADDINGS[document.balloon_padding] * size
    roundness = (
        document.balloon_roundness
        if document.balloon_roundness is not None
        else STYLE_ROUNDNESS[document.balloon_style]
    )
    n = 2.0 + (1.0 - roundness) * 8.0
    text = _said(balloon, document.balloon_case)
    reach = _reach(balloon.type, size)
    cap = max(size * 4, WIDEST * width - 2 * pad - 2 * reach)
    blocks = _blocks(text, cap, measurer, theme, level)
    if balloon.type == "caption":
        block = min(blocks, key=lambda blk: (len(blk.lines), blk.width))
        a, b = block.width / 2 + pad, len(block.lines) * block.advance / 2 + pad
        shape_n = n
    else:
        ratio = ASPECTS[balloon.aspect]
        scored = []
        for block in blocks:
            a, b = _fit(block, n, ratio, pad)
            scored.append((2 * (a + reach) > WIDEST * width, b, len(block.lines), block, a))
        scored.sort(key=lambda s: s[:3])
        _, b, _, block, a = scored[0]
        shape_n = n
    label = None
    if balloon.label:
        label = wrap(
            balloon.label,
            max(2 * (a + reach), 90.0),
            measurer,
            theme=theme,
            level="label",
            lead=False,
            italic=True,
        )
    return _Shape(
        index, balloon, level, size, block, a, b, shape_n, reach, label, 0.35 * theme.scale["label"]
    )


def _outline(shape: _Shape, seed: int) -> list[Vertex]:
    """The balloon's outline about its centre, before any tail is spliced in."""
    kind, a, b, n, size = shape.balloon.type, shape.a, shape.b, shape.n, shape.size
    if kind == "caption":
        return _vertices(
            [(a, -b), (a, 0.0), (a, b), (0.0, b), (-a, b), (-a, 0.0), (-a, -b), (0.0, -b)]
        )
    if kind in ("speech", "whisper"):
        return _vertices(_superellipse(a, b, n))
    base = _superellipse(a, b, n, 240)
    if kind == "thought":
        return _vertices(_cloud(base, size))
    if kind == "radio":
        samples = _resample(base, size * 0.8, even=True)
        points = [
            (p[0] + nx * shape.reach * (i % 2), p[1] + ny * shape.reach * (i % 2))
            for i, (p, (nx, ny)) in enumerate(samples)
        ]
        return _vertices(points)
    if kind == "weak":
        samples = _resample(base, size * 0.35)
        perimeter = size * 0.35 * len(samples)
        waves = max(8, round(perimeter / (size * 3.2)))
        points = [
            (
                p[0] + nx * shape.reach * _sin(TAU * waves * i / len(samples)),
                p[1] + ny * shape.reach * _sin(TAU * waves * i / len(samples)),
            )
            for i, (p, (nx, ny)) in enumerate(samples)
        ]
        return _vertices(points)
    return _vertices(_burst(a, b, n, size, seed))


def _cloud(base: list[Point], size: float) -> list[Point]:
    """`base` scalloped: round bumps standing out from it, about 2.6 type sizes apiece."""
    samples = _resample(base, size * 2.6)
    count = len(samples)
    points: list[Point] = []
    for i in range(count):
        p, q = samples[i][0], samples[(i + 1) % count][0]
        chord = _dist(p, q)
        mid = _lerp(p, q, 0.5)
        nx, ny = (q[1] - p[1]) / chord, -(q[0] - p[0]) / chord
        sag = 0.3 * chord
        radius = (chord * chord / 4 + sag * sag) / (2 * sag)
        centre = (mid[0] - nx * (radius - sag), mid[1] - ny * (radius - sag))
        start = _atan2(p[1] - centre[1], p[0] - centre[0])
        end = _atan2(q[1] - centre[1], q[0] - centre[0])
        sweep = (end - start + math.pi) % TAU - math.pi
        # The bump is the arc on the outward side of the chord.
        if (centre[0] + radius * _cos(start + sweep / 2) - mid[0]) * nx + (
            centre[1] + radius * _sin(start + sweep / 2) - mid[1]
        ) * ny < 0:
            sweep = sweep - math.copysign(TAU, sweep)
        for step in range(8):
            t = start + sweep * step / 8
            points.append((centre[0] + radius * _cos(t), centre[1] + radius * _sin(t)))
    return points


def _burst(a: float, b: float, n: float, size: float, seed: int) -> list[Point]:
    """A burst: valleys on the outline grown a little, spikes of uneven length between."""
    base = _superellipse(a * 1.06, b * 1.06, n, 240)
    samples = _resample(base, size * 3.0)
    count = len(samples)
    state = (seed * 2654435761 + 12345) & 0xFFFFFFFF
    points: list[Point] = []
    for i in range(count):
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        jitter = (state % 1000) / 1000.0
        p, (nx, ny) = samples[i][0], samples[i][1]
        q = samples[(i + 1) % count][0]
        mid = _lerp(p, q, 0.5)
        height = size * (1.0 + 0.9 * jitter)
        points.append(p)
        points.append((mid[0] + nx * height, mid[1] + ny * height))
    return points


# --------------------------------------------------------------------------
# Tails
# --------------------------------------------------------------------------


def _tail_path(
    kind: str, base_a: Point, base_b: Point, tip: Point, half_width: float
) -> list[Point]:
    """The tail from `base_a` out to `tip` and back to `base_b`, as the type draws it."""
    axis = (tip[0] - (base_a[0] + base_b[0]) / 2, tip[1] - (base_a[1] + base_b[1]) / 2)
    length = math.hypot(*axis) or 1.0
    ux, uy = axis[0] / length, axis[1] / length
    nx, ny = -uy, ux

    def at(side: Point, t: float, bend: float) -> Point:
        p = _lerp(side, tip, t)
        return (p[0] + nx * bend, p[1] + ny * bend)

    if kind == "curved":
        amplitude = min(0.14 * length, 3 * half_width + 3)
        steps = 8
        left = [at(base_a, k / steps, amplitude * _sin(TAU * k / steps)) for k in range(1, steps)]
        right = [
            at(base_b, k / steps, amplitude * _sin(TAU * k / steps))
            for k in range(steps - 1, 0, -1)
        ]
        return [base_a, *left, tip, *right, base_b]
    if kind == "weak":
        steps = max(6, round(length / 5))
        amplitude = 1.6
        waves = max(2, round(length / 14))
        left = [
            at(base_a, k / steps, amplitude * _sin(TAU * waves * k / steps))
            for k in range(1, steps)
        ]
        right = [
            at(base_b, k / steps, amplitude * _sin(TAU * waves * k / steps))
            for k in range(steps - 1, 0, -1)
        ]
        return [base_a, *left, tip, *right, base_b]
    if kind == "radio":
        jag = 1.7 * half_width
        return [
            base_a,
            at(base_a, 0.34, jag),
            at(base_a, 0.66, -jag),
            tip,
            at(base_b, 0.66, -jag),
            at(base_b, 0.34, jag),
            base_b,
        ]
    return [base_a, tip, base_b]


# --------------------------------------------------------------------------
# Placing
# --------------------------------------------------------------------------


@dataclass
class _Group:
    """One balloon, or a chain of `joined` ones set one above another on one axis."""

    members: list[_Shape]
    x: float = 0.0
    tops: list[float] = field(default_factory=list)

    @property
    def last(self) -> _Shape:
        return self.members[-1]

    @property
    def wide(self) -> float:
        return max(2 * shape.half_w for shape in self.members)


@dataclass
class _Tail:
    """The segment a tail occupies, for keeping tails apart."""

    start: Point
    end: Point
    half: float


def _label_above(shape: _Shape) -> bool:
    """Whether a balloon's `label` goes over it: where a tail leaves from below."""
    balloon = shape.balloon
    return bool(
        shape.label
        and balloon.tail != "none"
        and balloon.type != "caption"
        and (balloon.by or balloon.source)
        and balloon.source != "top"
    )


def _label_room(shape: _Shape) -> float:
    return shape.label.height + shape.label_gap if shape.label else 0.0


def _groups(voices: list[_Shape]) -> list[_Group]:
    groups: list[_Group] = []
    for shape in voices:
        if shape.balloon.joined and groups:
            groups[-1].members.append(shape)
        else:
            groups.append(_Group([shape]))
    return groups


def _lines(block: TextBlock, x: float, top: float, level: str, italic: bool) -> list[TextLine]:
    """A wrapped block as lines centred on `x`, from `top` down."""
    out: list[TextLine] = []
    for index, line in enumerate(block.lines):
        spans = tuple(
            TextSpan(
                text=span.text,
                font=span.font,
                weight=span.weight,
                style="italic"
                if italic and span.style == "normal" and span.font != "mono"
                else span.style,
            )
            for span in line.spans
            if span.text
        )
        if spans:
            out.append(
                TextLine(
                    FURNITURE_ROLE,
                    x=x,
                    y=top + block.baseline(index),
                    spans=spans,
                    level=level,
                    anchor="middle",
                )
            )
    return out


def _clip(points: list[Point], side: str, limit: float) -> list[Point]:
    """`points` cut flat on the frame: what lies beyond `limit` on `side` is dropped."""
    axis = 0 if side in ("left", "right") else 1
    sign = 1.0 if side in ("left", "top") else -1.0

    def inside(p: Point) -> bool:
        return sign * (p[axis] - limit) >= -1e-9

    def meet(p: Point, q: Point) -> Point:
        t = (limit - p[axis]) / (q[axis] - p[axis])
        out = [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]
        out[axis] = limit
        return (out[0], out[1])

    out: list[Point] = []
    for index, p in enumerate(points):
        q = points[(index + 1) % len(points)]
        if inside(p):
            out.append(p)
            if not inside(q):
                out.append(meet(p, q))
        elif inside(q):
            out.append(meet(p, q))
    return out


def _trail(start: Point, end: Point, size: float) -> list[tuple[float, float, float]]:
    """A thought's trail: three circles shrinking from the balloon to `end`."""
    length = _dist(start, end)
    radii = [size * 0.5, size * 0.38, size * 0.27]
    wanted = sum(2 * r for r in radii)
    if length < wanted:
        radii = [r * length / (wanted + 1e-9) for r in radii]
    ux, uy = (end[0] - start[0]) / (length or 1), (end[1] - start[1]) / (length or 1)
    stops = (0.18, 0.55, 0.9)
    return [
        (start[0] + ux * length * t, start[1] + uy * length * t, r)
        for t, r in zip(stops, radii, strict=True)
    ]


_BASES: dict[tuple[float, float, float], list[Vertex]] = {}


def _base(shape: _Shape) -> list[Vertex]:
    """The smooth outline a balloon's tail is first reckoned from, kept for reuse."""
    key = (round(shape.a, 2), round(shape.b, 2), shape.n)
    if key not in _BASES:
        _BASES[key] = _vertices(_superellipse(shape.a, shape.b, shape.n, 160))
    return _BASES[key]


class _Page:
    """The drawing as it is built: what is drawn, and what the tails must keep clear of."""

    def __init__(self, document: Document, theme: Theme, measurer: TextMeasurer, width: float):
        self.document = document
        self.theme = theme
        self.measurer = measurer
        self.width = width
        self.body = theme.scale["body"]
        self.primitives: list[Primitive] = []
        self.placed: dict[int, PlacedBalloon] = {}
        self.texts: list[Box] = []
        self.tails: list[_Tail] = []
        self.obstacles: list[Box] = []

    # -- aiming -------------------------------------------------------------

    def aim(self, shape: _Shape, centre: Point, anchors: dict[str, Point]) -> Point | None:
        """The point a balloon's tail aims at, or None for a balloon with no tail."""
        balloon = shape.balloon
        if balloon.tail == "none" or balloon.type == "caption":
            return None
        if balloon.by:
            return anchors[balloon.by]
        if balloon.source == "left":
            return (1.0, centre[1])
        if balloon.source == "right":
            return (self.width - 1.0, centre[1])
        if balloon.source == "top":
            return (centre[0], 1.0)
        return None

    @staticmethod
    def ends(shape: _Shape, target: Point, outline: list[Vertex]) -> tuple[Point, Point]:
        """Where a tail leaves a balloon and where it stops, both relative to its centre."""
        theta = _atan2(target[1], target[0])
        start = _hit(outline, theta)
        if shape.balloon.by:
            gap = _dist(start, target)
            reach = min(TAIL_SHARE * gap, TAIL_LONGEST * 2 * shape.b)
            return start, _lerp(start, target, reach / gap if gap else 0.0)
        return start, target

    def half_tail(self, shape: _Shape) -> float:
        return STYLE_TAIL[self.document.balloon_style] * shape.size

    # -- keeping clear ------------------------------------------------------

    def clear(self, group: _Group, x: float, anchors: dict[str, Point]) -> bool:
        """Whether the group at `x` leaves every earlier tail alone, and its own is free."""
        boxes: list[Box] = []
        for shape, top in zip(group.members, group.tops, strict=True):
            extra = _label_room(shape)
            boxes.append(
                (x - shape.half_w, top - extra, x + shape.half_w, top + 2 * shape.half_h + extra)
            )
        for box in boxes:
            for tail in self.tails:
                if segment_box_distance(tail.start, tail.end, box) < tail.half + CLEAR:
                    return False
        last = group.last
        centre = (x, group.tops[-1] + last.half_h)
        target = self.aim(last, centre, anchors)
        if target is None:
            return True
        local = (target[0] - centre[0], target[1] - centre[1])
        start, end = self.ends(last, local, _base(last))
        start = (start[0] + centre[0], start[1] + centre[1])
        end = (end[0] + centre[0], end[1] + centre[1])
        half = self.half_tail(last)
        for tail in self.tails:
            if segment_distance(start, end, tail.start, tail.end) < tail.half + half + CLEAR:
                return False
        for box in (*self.obstacles, *boxes[:-1]):
            if segment_box_distance(start, end, box) < half + CLEAR:
                return False
        return True

    def put(
        self,
        group: _Group,
        pad: float,
        columns: list[float],
        speaker_ids: dict[str, int],
        anchors: dict[str, Point],
    ) -> None:
        """Choose the group's x: the nearest to its speaker's column that keeps clear."""
        last = group.last
        balloon = last.balloon
        width = self.width
        low, high = pad + group.wide / 2, width - pad - group.wide / 2
        butted = next((m.balloon.butted for m in group.members if m.balloon.butted), "")
        if butted == "left":
            group.x = group.wide / 2 * (1 - BUTT_CUT)
            return
        if butted == "right":
            group.x = width - group.wide / 2 * (1 - BUTT_CUT)
            return
        if balloon.by:
            preferred = columns[speaker_ids[balloon.by]]
        elif balloon.source == "left":
            preferred = low + 0.2 * width
        elif balloon.source == "right":
            preferred = high - 0.2 * width
        else:
            preferred = columns[len(columns) // 2]
        preferred = max(low, min(high, preferred))
        step = 4.0
        offsets = [0.0]
        for k in range(1, int(width / step) + 1):
            offsets.extend((k * step, -k * step))
        for offset in offsets:
            x = preferred + offset
            if x < low or x > high:
                continue
            if self.clear(group, x, anchors):
                group.x = x
                return
        raise FitError(
            f"the tail of balloon {last.index + 1} cannot be kept clear of the ones before it "
            f"at this width: give the diagram more width, or put fewer balloons from the same "
            f"speaker in a row."
        )

    # -- drawing ------------------------------------------------------------

    def caption(self, shape: _Shape, box: Box) -> None:
        left, top, right, bottom = box
        cx, cy = (left + right) / 2, (top + bottom) / 2
        start = len(self.primitives)
        corners = ((left, top), (right, top), (right, bottom), (left, bottom))
        self.primitives.append(Polygon(self.theme.balloons.stroke, points=corners))
        block_top = cy - shape.block.height / 2
        self.primitives.extend(_lines(shape.block, cx, block_top, shape.level, True))
        text = (
            cx - shape.block.width / 2,
            block_top,
            cx + shape.block.width / 2,
            block_top + shape.block.height,
        )
        self.texts.append(text)
        tag_since(self.primitives, start, Item.entry("balloon", shape.index))
        self.placed[shape.index] = PlacedBalloon(
            shape.index,
            "caption",
            (cx, cy),
            box,
            corners,
            text,
            tuple(line.text for line in shape.block.lines),
        )
        self.obstacles.append(box)

    def balloon(
        self,
        members: list[_Shape],
        centres: list[Point],
        target: Point | None,
        *,
        label_below: bool = False,
        limit: float = 0.0,
    ) -> None:
        """Draw a balloon, or a chain of joined ones as one outline, with text and label."""
        theme = self.theme
        last = members[-1]
        kind = last.balloon.type
        half_tail = self.half_tail(last)
        count = len(members)
        start = len(self.primitives)
        outlines = [_outline(member, member.index) for member in members]
        neck = 0.85 * last.size
        windows = [
            (
                _atan2(neck, _radius(outline, math.pi / 2)),
                _atan2(neck, _radius(outline, 3 * math.pi / 2)),
            )
            for outline in outlines
        ]
        pieces: list[list[Vertex]] = []
        for position, outline in enumerate(outlines):
            working = outline
            if position < count - 1:
                working = _cut(working, math.pi / 2, windows[position][0])
            if position > 0:
                working = _cut(working, 3 * math.pi / 2, windows[position][1])
            pieces.append(working)

        segment: tuple[Point, Point] | None = None
        circles: list[tuple[float, float, float]] = []
        end_point: Point | None = None
        if target is not None:
            cx, cy = centres[-1]
            local = (target[0] - cx, target[1] - cy)
            theta = _atan2(local[1], local[0])
            half = _atan2(half_tail, _radius(outlines[-1], theta))
            base_a = _hit(outlines[-1], theta - half)
            base_b = _hit(outlines[-1], theta + half)
            first, tip = self.ends(last, local, outlines[-1])
            segment = ((first[0] + cx, first[1] + cy), (tip[0] + cx, tip[1] + cy))
            end_point = segment[1]
            if kind == "thought":
                circles = _trail(segment[0], segment[1], last.size)
                end_point = (circles[-1][0], circles[-1][1])
            else:
                style = last.balloon.tail
                if kind in ("weak", "radio") and style == "straight":
                    style = kind
                path = _tail_path(style, base_a, base_b, tip, half_tail)
                pieces[-1] = _cut(pieces[-1], theta, half, path)

        if count == 1:
            points = [(centres[0][0] + x, centres[0][1] + y) for _, (x, y) in pieces[0]]
        else:
            points = []
            for position in range(count):
                cx, cy = centres[position]
                below, above = windows[position]
                if position == 0:
                    path_ = _arc(pieces[0], math.pi / 2 + below, math.pi / 2 - below)
                elif position == count - 1:
                    path_ = _arc(pieces[position], 3 * math.pi / 2 + above, 3 * math.pi / 2 - above)
                else:
                    path_ = _arc(pieces[position], 3 * math.pi / 2 + above, math.pi / 2 - below)
                points.extend((cx + x, cy + y) for x, y in path_)
            for position in range(count - 2, 0, -1):
                cx, cy = centres[position]
                below, above = windows[position]
                path_ = _arc(pieces[position], math.pi / 2 + below, 3 * math.pi / 2 - above)
                points.extend((cx + x, cy + y) for x, y in path_)

        butt = next((m.balloon.butted for m in members if m.balloon.butted), "")
        if butt:
            edge = {"left": 0.0, "top": 0.0, "right": self.width, "bottom": limit}[butt]
            points = _clip(points, butt, edge)

        role = (
            theme.balloons.shout_stroke
            if kind == "shout"
            else theme.balloons.whisper_stroke
            if kind == "whisper"
            else theme.balloons.stroke
        )
        self.primitives.append(Polygon(role, points=tuple(points)))
        for ccx, ccy, radius in circles:
            self.primitives.append(
                Ellipse(theme.balloons.stroke, cx=ccx, cy=ccy, rx=radius, ry=radius)
            )
        if segment is not None and end_point is not None:
            self.tails.append(_Tail(segment[0], end_point, half_tail))

        outline_box = (
            min(p[0] for p in points),
            min(p[1] for p in points),
            max(p[0] for p in points),
            max(p[1] for p in points),
        )
        for member, (cx, cy) in zip(members, centres, strict=True):
            italic = member.balloon.type in ITALIC_TYPES
            top = cy - member.block.height / 2
            self.primitives.extend(_lines(member.block, cx, top, member.level, italic))
            text = (
                cx - member.block.width / 2,
                top,
                cx + member.block.width / 2,
                top + member.block.height,
            )
            self.texts.append(text)
            room = 0.0
            if member.label:
                above = _label_above(member) and not label_below
                label_top = (
                    cy - member.half_h - member.label.height - member.label_gap
                    if above
                    else cy + member.half_h + member.label_gap
                )
                self.primitives.extend(_lines(member.label, cx, label_top, "label", False))
                self.texts.append(
                    (
                        cx - member.label.width / 2,
                        label_top,
                        cx + member.label.width / 2,
                        label_top + member.label.height,
                    )
                )
                room = _label_room(member)
            box = (
                outline_box
                if count == 1
                else (
                    cx - member.half_w,
                    cy - member.half_h,
                    cx + member.half_w,
                    cy + member.half_h,
                )
            )
            self.obstacles.append(
                (
                    box[0],
                    box[1] - (room if _label_above(member) else 0.0),
                    box[2],
                    box[3] + (room if not _label_above(member) else 0.0),
                )
            )
            self.placed[member.index] = PlacedBalloon(
                member.index,
                member.balloon.type,
                (cx, cy),
                box,
                tuple(points) if count == 1 else (),
                text,
                tuple(line.text for line in member.block.lines),
                segment if member is last else None,
                tuple(circles) if member is last else (),
                target if member is last else None,
            )
        tag_since(self.primitives, start, Item.entry("balloon", members[0].index))


def balloons_drawing(document: Document, theme: Theme, measurer: TextMeasurer) -> BalloonsDrawing:
    """Lay the balloons out one row to a balloon, tails clear of each other.

    Raises:
        FitError: a word is wider than the widest balloon, or the tails cannot be kept
            apart at this width.
    """
    width = document.width if document.width else theme.canvas.width
    style = document.balloon_style
    speakers = document.balloon_speakers
    page = _Page(document, theme, measurer, width)
    body = page.body
    items = document.balloon_items
    shapes = [
        _shape(index, balloon, document, width, theme, measurer)
        for index, balloon in enumerate(items)
    ]
    framed = (
        document.balloon_frame
        or any(item.butted for item in items)
        or (style == "tintin" and any(item.type == "caption" for item in items))
    )
    pad = FRAME_PAD if framed else 2.0
    speaker_ids = {speaker.id: position for position, speaker in enumerate(speakers)}
    count = max(len(speakers), 1)
    columns = (
        [width * (i + 0.5) / count for i in range(count)]
        if speakers
        else [width / 6, width / 2, 5 * width / 6]
    )
    captions = [shape for shape in shapes if shape.balloon.type == "caption"]
    voices = [shape for shape in shapes if shape.balloon.type != "caption"]
    gridded = not speakers and all(
        shape.balloon.tail == "none" and not shape.balloon.source for shape in voices
    )

    # Captions, top-left, stacked; under `tintin` butted into the corner.
    cursor = 0.0
    for position, shape in enumerate(captions):
        w, h = 2 * shape.a, 2 * shape.b
        butted = shape.balloon.butted or ("top" if style == "tintin" else "")
        x0 = 0.0 if butted in ("top", "left") else pad
        if shape.balloon.butted == "right":
            x0 = width - w
        y0 = cursor if position else (0.0 if butted == "top" else pad)
        page.caption(shape, (x0, y0, x0 + w, y0 + h))
        cursor = y0 + h + 6.0
    top_edge = cursor + 2.0 if captions else pad

    speaker_points: list[tuple[str, Point]] = []
    if gridded:
        total = _grid(page, voices, top_edge, pad)
    else:
        groups = _groups(voices)
        row = 0.0 if voices and voices[0].balloon.butted == "top" else top_edge
        for group in groups:
            group.tops = []
            for position, shape in enumerate(group.members):
                above = _label_room(shape) if _label_above(shape) else 0.0
                below = _label_room(shape) if shape.label and not _label_above(shape) else 0.0
                cut = BUTT_CUT * shape.half_h if shape.balloon.butted in ("top", "bottom") else 0.0
                group.tops.append(row - (cut if shape.balloon.butted == "top" else 0.0) + above)
                row += 2 * shape.half_h - cut + above + below
                if position < len(group.members) - 1:
                    row += NECK_GAP * body
            row += ROW_GAP * body
        row -= ROW_GAP * body
        butt_bottom = bool(voices) and voices[-1].balloon.butted == "bottom"
        base_top = row + (0.0 if butt_bottom else BASE_GAP * body)
        figure = FIGURE_HEIGHT * FIGURE_UNIT * body / 11 if document.balloon_figures else 0.0
        anchors: dict[str, Point] = {}
        for speaker in speakers:
            x = columns[speaker_ids[speaker.id]]
            anchors[speaker.id] = (x, base_top - 1.0 if figure else base_top + 1.0)
            speaker_points.append((speaker.id, anchors[speaker.id]))
        name_top = base_top + (figure + 4.0 if figure else 6.0)

        for group in groups:
            page.put(group, pad, columns, speaker_ids, anchors)
            centres = [
                (group.x, top + shape.half_h)
                for shape, top in zip(group.members, group.tops, strict=True)
            ]
            limit = group.tops[-1] + 2 * group.last.half_h * 1.0
            limit = limit - BUTT_CUT * group.last.half_h
            page.balloon(
                group.members, centres, page.aim(group.last, centres[-1], anchors), limit=limit
            )

        total = row if butt_bottom else row + pad
        for speaker in speakers:
            x = columns[speaker_ids[speaker.id]]
            start = len(page.primitives)
            if figure:
                page.primitives.extend(stick_figure(x, base_top + figure, FIGURE_UNIT * body / 11))
            name = wrap(
                speaker.name,
                max(width / count - 8.0, 1.0),
                measurer,
                theme=theme,
                level="body",
                lead=False,
            )
            page.primitives.extend(_lines(name, x, name_top, "body", False))
            page.texts.append(
                (x - name.width / 2, name_top, x + name.width / 2, name_top + name.height)
            )
            tag_since(
                page.primitives,
                start,
                Item.entry(
                    "speaker",
                    speaker.id,
                    touches=tuple(
                        f"balloon:{shape.index}"
                        for shape in voices
                        if shape.balloon.by == speaker.id
                    ),
                ),
            )
            total = max(total, name_top + name.height + pad)

    if framed:
        page.primitives.insert(
            0,
            Polygon(
                theme.balloons.stroke,
                points=((0.0, 0.0), (width, 0.0), (width, total), (0.0, total)),
            ),
        )
    scene = Scene(
        width=width,
        height=total,
        primitives=tuple(page.primitives),
        title=document.title,
        description=document.description,
    )
    return BalloonsDrawing(
        scene=scene,
        balloons=tuple(page.placed[index] for index in sorted(page.placed)),
        speakers=tuple(speaker_points),
        framed=framed,
        texts=tuple(page.texts),
    )


def _grid(page: _Page, cells: list[_Shape], top: float, pad: float) -> float:
    """Balloons with no tails, in a grid of up to four to a row, a label under each."""
    if not cells:
        return top + pad
    across = min(4, len(cells))
    column = (page.width - 2 * pad) / across
    row_top = top
    gap = ROW_GAP * page.body
    for start in range(0, len(cells), across):
        row = cells[start : start + across]
        tall = max(2 * shape.half_h for shape in row)
        label = max(_label_room(shape) for shape in row)
        for slot, shape in enumerate(row):
            centre = (pad + column * (slot + 0.5), row_top + tall / 2)
            page.balloon([shape], [centre], None, label_below=True)
        row_top += tall + label + gap
    return row_top - gap + pad


# --------------------------------------------------------------------------
# The script
# --------------------------------------------------------------------------


def _speaker_name(document: Document, balloon: Balloon) -> str:
    for speaker in document.balloon_speakers:
        if speaker.id == balloon.by:
            return speaker.name
    return ""


def balloons_text(document: Document, width: int, charset: str) -> str:
    """The balloons as a script, in comic-script layout: `2. ANA (whisper): ...`.

    One numbered line (wrapped, the continuation indented) per balloon, in reading
    order. A caption is `CAPTION:` and takes no number; an off-panel voice says where
    it comes from, `VOICE (off, left)`; a balloon joined to the one before says
    `(cont'd)`; a `label` follows in square brackets. Case follows `case`.

    Raises:
        FitError: a word is wider than the width.
    """
    entries: list[tuple[str, str, str, str, str]] = []
    number = 0
    for position, balloon in enumerate(document.balloon_items):
        pointer = f"/balloons/{position}/text"
        text = " ".join(label_lines(balloon.text, charset, pointer))
        if document.balloon_case == "upper":
            text = _upper(text)
        if balloon.type == "caption":
            head = "CAPTION:"
        else:
            number += 1
            name = _speaker_name(document, balloon).upper()
            modifiers = []
            if balloon.type != "speech":
                modifiers.append(balloon.type)
            if balloon.source:
                name = name or "VOICE"
                modifiers.append(f"off, {balloon.source}")
            if balloon.joined:
                modifiers.append("cont'd")
            name = name or "VOICE"
            who = f"{name} ({', '.join(modifiers)})" if modifiers else name
            head = f"{number}. {who}:"
        note = ""
        if balloon.label:
            note = " ".join(label_lines(balloon.label, charset, f"/balloons/{position}/label"))
        entries.append((spelt(head, charset, pointer), text, note, pointer, ""))
    # The longest word of any balloon, beside the widest head, decides the width asked for.
    widest_head = max((cells(head) for head, *_ in entries), default=0) + 1
    words_fit(
        [(text, pointer) for _, text, _, pointer, _ in entries],
        max(width - widest_head, 1),
        width,
        extra=widest_head,
    )
    lines: list[str] = []
    for head, text, note, pointer, _ in entries:
        room = max(width - cells(head) - 1, 1)
        body = wrapped(text, room, pointer, width, extra=cells(head) + 1)
        lines.append(f"{head} {body[0]}")
        lines.extend(" " * (cells(head) + 1) + more for more in body[1:])
        if note:
            lines.extend(
                " " * 3 + row
                for row in wrapped(f"[{note}]", max(width - 3, 1), pointer, width, extra=3)
            )
    lines.extend(caption_lines(document.caption, width, charset))
    return finished(lines)


__all__ = [
    "BalloonsDrawing",
    "PlacedBalloon",
    "balloons_drawing",
    "balloons_scene",
    "balloons_text",
    "point_in_polygon",
    "segment_box_distance",
    "segment_distance",
    "segments_cross",
]
