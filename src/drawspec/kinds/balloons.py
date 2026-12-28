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
from itertools import pairwise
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
from drawspec.text.maths import around_maths
from drawspec.text.measure import TextMeasurer
from drawspec.text.wrap import TextBlock, wrap
from drawspec.textgrid import (
    caption_lines,
    cells,
    finished,
    label_lines,
    labelled,
    too_wide,
    wrapped,
)
from drawspec.theme import Theme

Point = tuple[float, float]
Box = tuple[float, float, float, float]

#: How far from a balloon to its speaker a tail reaches: about half to three fifths
#: [CBG], so a tail points the way and does not touch.
TAIL_SHARE: Final = 0.55

#: The longest and shortest a tail is drawn, in balloon heights (the `tintin` style's is
#: shorter): a tail 55 % of the way down a tall staircase would be a needle, so it stops
#: here when that is shorter, and a short gap does not shrink it to a stub. A tail is thin
#: where it meets the balloon, never wide: its base is a tenth of the balloon's width,
#: kept between 0.4 and 0.9 type sizes (6 to 14 px at the normal size).
TAIL_LONGEST: Final = 0.85
TAIL_LONGEST_TINTIN: Final = 0.95
#: Under `tintin` a bolt stops well short of the speaker: this share of an ordinary tail.
TAIL_BOLT_TINTIN: Final = 0.8
TAIL_SHORTEST: Final = 0.4
TAIL_BASE: Final = 0.10
"""A tail's base width, as a share of the balloon's width."""
TAIL_BASE_LEAST: Final = 0.4
TAIL_BASE_MOST: Final = 0.9
"""A tail's base width, least and most, in type sizes."""

#: Where a tail leaves a balloon with a speaker below it, after Hergé: from the side of
#: the bottom edge away from the speaker, this share of the half width off the centre, and
#: crossing diagonally toward the speaker, between the least and the most degrees from
#: the vertical. Balloons are set aside from their speakers by `TAIL_AIM` (the tangent of
#: the angle wanted) times the drop, up to `LEAN_MOST` of the drawing's width.
TAIL_OFFSET: Final = 0.5
TAIL_LEAST_ANGLE: Final = 38.0
TAIL_MOST_ANGLE: Final = 60.0
TAIL_AIM: Final = 1.0
LEAN_MOST: Final = 0.17

#: How far a curved tail bows off its chord, as a share of its length.
TAIL_BOW: Final = 0.18
#: A weak tail's wobble: its wavelength and amplitude in type sizes, and how far it bows.
WEAK_WAVELENGTH: Final = 1.7
WEAK_WOBBLE: Final = 0.17
WEAK_BOW: Final = 0.1
#: A bolt (a `snake` tail, a radio's) runs `BOLT_RUN` of its length straight toward the
#: speaker, jogs sideways by `BOLT_JOG` of it at about `BOLT_TURN` degrees to that
#: direction, and resumes for the rest; each of the three varies a little by balloon.
BOLT_RUN: Final = (0.49, 0.03)
BOLT_JOG: Final = (0.08, 0.01)
BOLT_TURN: Final = (80.0, 10.0)
#: A `bolt` tail's three fragments are each bowed off their chord by `BOLT_CURVE` of their
#: length (varying a little by balloon), all the same way round, and meet in angles.
BOLT_CURVE: Final = (0.02, 0.005)
#: Hergé's own bolt, as measured (see the proposal): a short first fragment, a short jog at
#: about 70 degrees to the tail's direction, and a long last fragment tapering to the point.
HERGE_RUN: Final = (0.25, 0.05)
HERGE_JOG: Final = (0.12, 0.015)
HERGE_TURN: Final = (70.0, 8.0)
#: Under `tintin` a tail's base is this many type sizes wide (about 0.55 of a capital's height).
TAIL_BASE_TINTIN: Final = 0.42
#: A smooth `snake` tail pushes the bends of its bolt this much farther from the chord.
SNAKE_BEND: Final = 1.7
#: A thought's trail: the radii of its three circles, in type sizes, how far the first
#: sits inside the cloud's edge as a share of its radius, how far the trail bows, and the
#: gap `apart` leaves between circles as a share of the smaller one's radius.
TRAIL_RADII: Final = (0.95, 0.6, 0.36)
TRAIL_INSET: Final = 0.5
TRAIL_BOW: Final = 0.1
TRAIL_GAP: Final = 0.45

#: A thought cloud's bumps: between `CLOUD_LEAST` and `CLOUD_MOST` of them, about one for
#: every `CLOUD_EACH` type sizes of the text shape's perimeter, their centres on that
#: shape and `CLOUD_STEP` of their radius apart; the radii vary by up to `CLOUD_VARY` of
#: the mean either way, so the outline keeps the shape's own silhouette.
CLOUD_LEAST: Final = 14
CLOUD_MOST: Final = 24
CLOUD_EACH: Final = 2.4
CLOUD_VARY: Final = 0.18
CLOUD_STEP: Final = 1.3

#: A shout's spikes: between `SHOUT_LEAST` and `SHOUT_MOST` of them in a regular ring,
#: one for every `SHOUT_EACH` type sizes of perimeter, `SHOUT_HEIGHT` type sizes tall
#: and varying by up to `SHOUT_VARY` of that either way.
SHOUT_LEAST: Final = 16
SHOUT_MOST: Final = 28
SHOUT_EACH: Final = 1.9
SHOUT_HEIGHT: Final = 1.5
SHOUT_VARY: Final = 0.25
#: A shout's tail is `SHOUT_BASE` type sizes wide at its base (it is drawn in the heavy
#: stroke); it is one more, longer spike of the ring (its base the valley before to the
#: valley after, like any spike's) and leans at most `SHOUT_CONE` radians off its outward
#: direction.
SHOUT_BASE: Final = 1.2
SHOUT_CONE: Final = math.radians(24)

#: The corner of a rectangular balloon, in body-text sizes, one value for the whole
#: drawing: the radius of a `tintin` speech balloon's rounded corner and the notch cut
#: from each corner of a `notched` one. Hergé's are small, and alike on every balloon,
#: whatever its size.
CORNER: Final = 0.3
NOTCH: Final = 0.3

#: Daylight kept between a balloon and anything else's line. A balloon either
#: overlaps nothing or clears it by this much; nothing just touches.
CLEAR: Final = 7.0

#: The text size of each `size`, as the theme's type levels.
LEVELS: Final = {"small": "label", "normal": "body", "large": "heading"}

#: The proportions each `aspect` is fitted to: balloon width over height.
ASPECTS: Final = {"wide": 1.9, "round": 1.25, "tall": 0.85}

#: The room between the text and the outline, in type sizes, by `padding`.
PADDINGS: Final = {"tight": 0.35, "normal": 0.7, "loose": 1.15}

#: The `roundness` of each `style`.
STYLE_ROUNDNESS: Final = {"oval": 1.0, "tintin": 0.3}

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


class _Stream:
    """A small integer LCG: the same irregularity on every platform, no `random`."""

    def __init__(self, seed: int):
        self.state = (seed * 2654435761 + 12345) & 0xFFFFFFFF

    def __call__(self) -> float:
        """The next number in [0, 1)."""
        self.state = (self.state * 1103515245 + 12345) & 0x7FFFFFFF
        return ((self.state >> 8) & 0xFFFF) / 65536.0


def _walk(points: list[Point], marks: list[float]) -> list[Point]:
    """The points at arc lengths `marks` (ascending, within one lap) along a closed curve."""
    count = len(points)
    lengths = [_dist(points[i], points[(i + 1) % count]) for i in range(count)]
    out: list[Point] = []
    index, walked = 0, 0.0
    for target in marks:
        while walked + lengths[index] < target and index < count - 1:
            walked += lengths[index]
            index += 1
        t = (target - walked) / lengths[index] if lengths[index] else 0.0
        out.append(_lerp(points[index], points[(index + 1) % count], min(1.0, max(0.0, t))))
    return out


def _perimeter(points: list[Point]) -> float:
    return sum(_dist(points[i], points[(i + 1) % len(points)]) for i in range(len(points)))


def _rounded(a: float, b: float, r: float) -> list[Point]:
    """A rectangle `2a` by `2b` with corners of radius `r`, clockwise from the right."""
    points: list[Point] = [(a, 0.0)]
    centres = ((a - r, b - r), (r - a, b - r), (r - a, r - b), (a - r, r - b))
    middles = ((0.0, b), (-a, 0.0), (0.0, -b), (a, 0.0))
    for corner, (cx, cy) in enumerate(centres):
        for step in range(9):
            t = (corner + step / 8) * math.pi / 2
            points.append((cx + r * _cos(t), cy + r * _sin(t)))
        points.append(middles[corner])
    return points[:-1]


def _notched(
    a: float, b: float, r: float, cut: tuple[bool, bool, bool, bool] = (True,) * 4
) -> list[Point]:
    """A rectangle `2a` by `2b` with a concave notch of radius `r` cut from each corner,
    clockwise from the right: Hergé's balloon. The notch is a quarter circle about the
    corner, so the outline turns in and out again instead of round the corner. `cut` says
    which corners (bottom right, bottom left, top left, top right) are notched; a corner
    against the frame is left square."""
    points: list[Point] = [(a, 0.0)]
    corners = ((a, b), (-a, b), (-a, -b), (a, -b))
    middles = ((0.0, b), (-a, 0.0), (0.0, -b), (a, 0.0))
    for index, (cx, cy) in enumerate(corners):
        if not cut[index]:
            points.append((cx, cy))
            points.append(middles[index])
            continue
        # Each notch runs from `r` before the corner on the edge being walked to `r` after.
        entry = ((0, -1), (1, 0), (0, 1), (-1, 0))[index]
        exit_ = ((-1, 0), (0, -1), (1, 0), (0, 1))[index]
        start = (cx + entry[0] * r, cy + entry[1] * r)
        end = (cx + exit_[0] * r, cy + exit_[1] * r)
        first = _atan2(start[1] - cy, start[0] - cx)
        last = _atan2(end[1] - cy, end[0] - cx)
        sweep = (last - first + math.pi) % TAU - math.pi
        for step in range(7):
            t = first + sweep * step / 6
            points.append((cx + r * _cos(t), cy + r * _sin(t)))
        points.append(middles[index])
    return points[:-1]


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
    """Where the ray from the centre at `theta` leaves `outline`.

    The outline's stored angles are only a way to find the place (a spike can turn its own
    back on itself), so the segments about that place are searched for the farthest the
    ray crosses.
    """
    angles = [angle for angle, _ in outline]
    theta %= TAU
    count = len(outline)
    after = bisect_right(angles, theta) % count
    dx, dy = _cos(theta), _sin(theta)
    best: tuple[float, Point] | None = None
    for k in range(after - 7, after + 7):
        p, q = outline[k % count][1], outline[(k + 1) % count][1]
        ex, ey = q[0] - p[0], q[1] - p[1]
        denominator = ex * dy - ey * dx
        if abs(denominator) < 1e-9:
            continue
        s = -(p[0] * dy - p[1] * dx) / denominator
        along = (p[0] + s * ex) * dx + (p[1] + s * ey) * dy
        if -1e-9 <= s <= 1 + 1e-9 and along > 0 and (best is None or along > best[0]):
            best = (along, (p[0] + s * ex, p[1] + s * ey))
    if best is not None:
        return best[1]
    p, q = outline[after - 1][1], outline[after][1]
    ex, ey = q[0] - p[0], q[1] - p[1]
    denominator = ex * dy - ey * dx
    if abs(denominator) < 1e-9:
        return p
    s = max(0.0, min(1.0, -(p[0] * dy - p[1] * dx) / denominator))
    return (p[0] + s * ex, p[1] + s * ey)


def _radius(outline: list[Vertex], theta: float) -> float:
    x, y = _hit(outline, theta)
    return math.hypot(x, y)


def _bottom(outline: list[Vertex], x: float) -> Point:
    """The point of `outline` on its lower side at abscissa `x`: the lowest it has there."""
    best: Point | None = None
    for k, (_, p) in enumerate(outline):
        q = outline[(k + 1) % len(outline)][1]
        if (p[0] - x) * (q[0] - x) > 0 or p[0] == q[0] or max(p[1], q[1]) <= 0:
            continue
        y = p[1] + (q[1] - p[1]) * (x - p[0]) / (q[0] - p[0])
        if y > 0 and (best is None or y > best[1]):
            best = (x, y)
    return best if best is not None else _hit(outline, _atan2(1.0, x))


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
    return "".join(
        piece if piece.startswith("`") else around_maths(piece, str.upper)
        for piece in _CODE.split(text)
    )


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
    boxy: bool = False
    """A rounded rectangle (the `tintin` style's speech) rather than a superellipse."""
    notched: bool = False
    """A rectangle with a notch cut from each corner (Hergé's) rather than a smooth shape."""
    square: bool = False
    """A plain rectangle."""
    corner: float = 0.0
    """The radius of a rounded corner, the same for every balloon in the drawing."""
    notch: float = 0.0
    """The size of a notch, likewise."""

    @property
    def half_w(self) -> float:
        return self.a + self.reach

    @property
    def half_h(self) -> float:
        return self.b + self.reach


def _cloud_layout(a: float, b: float, n: float, size: float) -> tuple[int, float]:
    """How many bumps a cloud round a text shape with semi-axes `a` and `b` has, and the
    mean radius of each: more of them, and smaller, round a longer perimeter."""
    perimeter = _perimeter(_superellipse(a, b, n, 96))
    count = max(CLOUD_LEAST, min(CLOUD_MOST, round(perimeter / (CLOUD_EACH * size))))
    return count, perimeter / count / CLOUD_STEP


def _reach(kind: str, size: float) -> float:
    return {
        "shout": size * SHOUT_HEIGHT * (1 + SHOUT_VARY) * 1.3,
        "radio": size * 0.55,
        "weak": size * 0.22,
        "thought": size * 0.6 * 1.8,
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
    notched = document.balloon_corners == "notched" and balloon.type in (
        "speech",
        "whisper",
        "caption",
    )
    square = document.balloon_corners == "square" and balloon.type in (
        "speech",
        "whisper",
        "caption",
    )
    n = 2.0 + (1.0 - (0.0 if notched or square else roundness)) * 8.0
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
    if balloon.type == "thought":
        reach = (1 + CLOUD_VARY) * _cloud_layout(a, b, shape_n, size)[1]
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
        index,
        balloon,
        level,
        size,
        block,
        a,
        b,
        shape_n,
        reach,
        label,
        0.35 * theme.scale["label"],
        document.balloon_style == "tintin"
        and document.balloon_roundness is None
        and not notched
        and not square,
        notched,
        square,
        CORNER * theme.scale["body"],
        NOTCH * theme.scale["body"],
    )


def _body(shape: _Shape, count: int = 192) -> list[Point]:
    """The smooth shape a balloon is drawn from, before spikes, waves or a tail."""
    if shape.square:
        a, b = shape.a, shape.b
        return [(a, 0.0), (a, b), (0.0, b), (-a, b), (-a, 0.0), (-a, -b), (0.0, -b), (a, -b)]
    if shape.notched:
        return _notched(shape.a, shape.b, min(shape.notch, 0.3 * min(shape.a, shape.b)))
    if shape.boxy:
        return _rounded(shape.a, shape.b, min(shape.corner, 0.5 * shape.b, 0.5 * shape.a))
    return _superellipse(shape.a, shape.b, shape.n, count)


def _outline(shape: _Shape, seed: int) -> list[Vertex]:
    """The balloon's outline about its centre, before any tail is spliced in."""
    kind, a, b, n, size = shape.balloon.type, shape.a, shape.b, shape.n, shape.size
    if kind == "caption":
        if shape.notched:
            return _vertices(_body(shape))
        return _vertices(
            [(a, -b), (a, 0.0), (a, b), (0.0, b), (-a, b), (-a, 0.0), (-a, -b), (0.0, -b)]
        )
    if kind in ("speech", "whisper"):
        return _vertices(_body(shape))
    base = _superellipse(a, b, n, 240)
    rnd = _Stream(seed)
    if kind == "thought":
        return _vertices(_cloud(shape, rnd))
    perimeter = _perimeter(base)
    if kind == "radio":
        # An even zigzag: valleys on the outline, tips between them, every gap alike, the
        # count chosen so that the teeth divide the perimeter exactly.
        teeth = max(10, round(perimeter / (size * 1.7)))
        valleys = _walk(base, [perimeter * i / teeth for i in range(teeth)])
        tips = _walk(base, [perimeter * (i + 0.5) / teeth for i in range(teeth)])
        points: list[Point] = []
        for valley, tip in zip(valleys, tips, strict=True):
            grown = 1.0 + shape.reach / (math.hypot(*tip) or 1.0)
            points.extend((valley, (tip[0] * grown, tip[1] * grown)))
        return _vertices(points)
    if kind == "weak":
        samples = _resample(base, size * 0.35)
        perimeter = size * 0.35 * len(samples)
        waves = max(8, round(perimeter / (size * 3.2)))
        points = []
        for i, (p, (nx, ny)) in enumerate(samples):
            lift = shape.reach * _sin(TAU * waves * i / len(samples))
            points.append((p[0] + nx * lift, p[1] + ny * lift))
        return _vertices(points)
    return _vertices(_burst(a, b, n, size, rnd))


def _cloud(shape: _Shape, rnd: _Stream) -> list[Point]:
    """The outline of a cloud: circular bumps centred on the text's shape, drawn as the
    outer contour of their overlap.

    The bumps are evenly spaced on the shape itself, so the cloud keeps its silhouette;
    their radii differ by no more than `CLOUD_VARY` either way, and each is wide enough
    to overlap its neighbours, so the outline has no dent and no flat run.
    """
    count, mean = _cloud_layout(shape.a, shape.b, shape.n, shape.size)
    base = _superellipse(shape.a, shape.b, shape.n, 240)
    perimeter = _perimeter(base)
    centres = _walk(base, [perimeter * i / count for i in range(count)])
    radii = [mean * (1.0 + CLOUD_VARY * (2 * rnd() - 1)) for _ in range(count)]
    cusps: list[Point] = []
    for i in range(count):
        j = (i + 1) % count
        (x0, y0), (x1, y1) = centres[i], centres[j]
        gap = _dist(centres[i], centres[j]) or 1.0
        along = (gap * gap + radii[i] ** 2 - radii[j] ** 2) / (2 * gap)
        half = math.sqrt(max(radii[i] ** 2 - along * along, 0.0))
        ex, ey = (x1 - x0) / gap, (y1 - y0) / gap
        foot = (x0 + ex * along, y0 + ey * along)
        one = (foot[0] - ey * half, foot[1] + ex * half)
        two = (foot[0] + ey * half, foot[1] - ex * half)
        cusps.append(one if math.hypot(*one) >= math.hypot(*two) else two)
    points: list[Point] = []
    for i in range(count):
        (cx, cy), radius = centres[i], radii[i]
        start, end = cusps[i - 1], cusps[i]
        first = _atan2(start[1] - cy, start[0] - cx)
        sweep = (_atan2(end[1] - cy, end[0] - cx) - first) % TAU
        for step in range(8):
            t = first + sweep * step / 8
            points.append((cx + radius * _cos(t), cy + radius * _sin(t)))
    origin = min(range(len(points)), key=lambda k: _atan2(points[k][1], points[k][0]) % TAU)
    return points[origin:] + points[:origin]


def _burst(
    a: float,
    b: float,
    n: float,
    size: float,
    rnd: _Stream,
) -> list[Point]:
    """A burst: a regular ring of sharp spikes round the text's shape, their heights
    varying by `SHOUT_VARY`.

    Each spike's tip lies on a ray from the burst's centre through the middle of its
    foot; a wide ellipse has two centres, one for each half, so the rays fan out evenly
    along its length rather than crowding the ends.
    """
    base = _superellipse(a * 1.04, b * 1.04, n, 240)
    perimeter = _perimeter(base)
    spikes = max(SHOUT_LEAST, min(SHOUT_MOST, round(perimeter / (SHOUT_EACH * size))))
    feet = [perimeter * i / spikes for i in range(spikes)]
    valleys = _walk(base, feet)
    tips = _walk(base, [perimeter * (i + 0.5) / spikes for i in range(spikes)])
    focus = 0.6 * (a - b) if a > 1.45 * b else 0.0
    points: list[Point] = []
    for i in range(spikes):
        foot = tips[i]
        cx = max(-focus, min(focus, foot[0]))
        dx, dy = foot[0] - cx, foot[1]
        norm = math.hypot(dx, dy) or 1.0
        height = size * SHOUT_HEIGHT * (1.0 + SHOUT_VARY * (2 * rnd() - 1))
        points.append(valleys[i])
        points.append((foot[0] + dx / norm * height, foot[1] + dy / norm * height))
    return points


# --------------------------------------------------------------------------
# Tails
# --------------------------------------------------------------------------


def snake_spine(
    foot: Point,
    tip: Point,
    side: float,
    seed: int = 0,
    specs: tuple[tuple[float, float], tuple[float, float], tuple[float, float]] | None = None,
) -> list[Point]:
    """The centre line of a bolt (a `snake` tail, a radio's) from `foot` to `tip`.

    After Hergé it leaves already heading toward the speaker, runs about half its length,
    jogs sideways (to the `side` given by the sign of `side`) and resumes toward the
    speaker for the rest, the last stroke shorter than the first. The run, the jog's
    length and its angle vary a little with `seed`; a `seed` of -1 is the plain bolt.
    """
    length = _dist(foot, tip) or 1.0
    dx, dy = (tip[0] - foot[0]) / length, (tip[1] - foot[1]) / length
    nx, ny = -dy, dx
    sign = 1.0 if side >= 0 else -1.0
    rnd = _Stream(seed + 7)

    def vary(spec: tuple[float, float]) -> float:
        return spec[0] if seed < 0 else spec[0] + spec[1] * (2 * rnd() - 1)

    run_spec, jog_spec, turn_spec = specs or (BOLT_RUN, BOLT_JOG, BOLT_TURN)
    run, jog = vary(run_spec), vary(jog_spec) * length
    turn = math.radians(vary(turn_spec))
    along, across = jog * _cos(turn), jog * _sin(turn)

    def stroke(run: float) -> list[Point]:
        # The first and last strokes lean equally to the side the jog leaves, so both
        # head near the speaker while the jog carries the line across.
        lean = sign * across / 2
        one = (
            foot[0] + dx * run * length + nx * lean,
            foot[1] + dy * run * length + ny * lean,
        )
        two = (
            one[0] + dx * along - nx * sign * across,
            one[1] + dy * along - ny * sign * across,
        )
        return [foot, one, two, tip]

    spine = stroke(run)
    while specs is None and run < 0.6 and _dist(spine[2], tip) >= _dist(spine[0], spine[1]):
        run += 0.01
        spine = stroke(run)
    return spine


def bolt_fragments(foot: Point, tip: Point, side: float, seed: int = 0) -> list[list[Point]]:
    """The three fragments of Hergé's bolt from `foot` to `tip`: the corners of
    `snake_spine`, but each fragment a slight curve, all bowed the same way round, so the
    joints stay angles while the whole follows one gentle arc toward the speaker."""
    corners = snake_spine(foot, tip, side, seed, (HERGE_RUN, HERGE_JOG, HERGE_TURN))
    rnd = _Stream(seed + 31)
    curve = BOLT_CURVE[0] + (0.0 if seed < 0 else BOLT_CURVE[1] * (2 * rnd() - 1))
    flip = 1.0 if side >= 0 else -1.0
    out: list[list[Point]] = []
    for p, q in pairwise(corners):
        length = _dist(p, q) or 1.0
        nx, ny = -(q[1] - p[1]) / length, (q[0] - p[0]) / length
        lift = 2 * flip * curve * length
        control = ((p[0] + q[0]) / 2 + nx * lift, (p[1] + q[1]) / 2 + ny * lift)
        steps = 8
        out.append(
            [
                (
                    (1 - t) ** 2 * p[0] + 2 * (1 - t) * t * control[0] + t * t * q[0],
                    (1 - t) ** 2 * p[1] + 2 * (1 - t) * t * control[1] + t * t * q[1],
                )
                for t in (k / steps for k in range(steps + 1))
            ]
        )
    return out


def _pushed(spine: list[Point]) -> list[Point]:
    """`spine` with its inner corners pushed `SNAKE_BEND` times farther from the chord."""
    ends = spine[0], spine[-1]
    return [
        ends[0],
        *(
            (c[0] + SNAKE_BEND * (p[0] - c[0]), c[1] + SNAKE_BEND * (p[1] - c[1]))
            for p in spine[1:-1]
            for c in (_lerp(ends[0], ends[1], _chord(spine, p)),)
        ),
        ends[1],
    ]


def _smooth(spine: list[Point], steps: int = 10) -> list[Point]:
    """`spine` with its corners rounded: straight to the middle of each stroke, a
    quadratic curve about each corner between the middles, so the line is one smooth S."""
    middles = [_lerp(p, q, 0.5) for p, q in pairwise(spine)]
    out: list[Point] = [spine[0]]
    for k in range(1, len(spine) - 1):
        start, end, control = middles[k - 1], middles[k], spine[k]
        for step in range(0 if k == 1 else 1, steps + 1):
            t, u = step / steps, 1 - step / steps
            out.append(
                (
                    u * u * start[0] + 2 * u * t * control[0] + t * t * end[0],
                    u * u * start[1] + 2 * u * t * control[1] + t * t * end[1],
                )
            )
    out.append(spine[-1])
    return out


def _chord(spine: list[Point], p: Point) -> float:
    """How far along the chord of `spine` the foot of the perpendicular from `p` falls."""
    (x0, y0), (x1, y1) = spine[0], spine[-1]
    length = (x1 - x0) ** 2 + (y1 - y0) ** 2 or 1.0
    return ((p[0] - x0) * (x1 - x0) + (p[1] - y0) * (y1 - y0)) / length


def _bolt(
    spine: list[Point],
    base_a: Point,
    base_b: Point,
    half_width: float,
    smooth: bool = False,
    hold: float = 0.0,
) -> list[Point]:
    """The outline of a thin tail along `spine`: `half_width` wide at the foot and
    narrowing to the point (after the first `hold` of its length, which keeps its width),
    its corners mitred (up to twice the width)."""
    lengths = [_dist(p, q) for p, q in pairwise(spine)]
    total = sum(lengths) or 1.0
    walked = 0.0
    widths: list[float] = []
    directions: list[Point] = []
    for k in range(1, len(spine) - 1):
        walked += lengths[k - 1]
        normals = []
        for p, q in ((spine[k - 1], spine[k]), (spine[k], spine[k + 1])):
            run = _dist(p, q) or 1.0
            normals.append((-(q[1] - p[1]) / run, (q[0] - p[0]) / run))
        mx, my = normals[0][0] + normals[1][0], normals[0][1] + normals[1][1]
        norm = math.hypot(mx, my) or 1.0
        mx, my = mx / norm, my / norm
        miter = min(1.0 / max(mx * normals[0][0] + my * normals[0][1], 0.5), 2.0)
        width = half_width * (1.0 - max(walked / total - hold, 0.0) / (1.0 - hold)) * miter
        if smooth:
            # A bend sharper than the tail is wide would fold its inner edge over itself.
            a, b, c = spine[k - 1], spine[k], spine[k + 1]
            area2 = abs(_cross(a, b, c))
            if area2 > 1e-9:
                width = min(width, 0.7 * _dist(a, b) * _dist(b, c) * _dist(c, a) / (2 * area2))
        widths.append(width)
        directions.append((mx, my))
    if smooth:
        for _ in range(6):
            widths = [
                (widths[max(k - 1, 0)] + 2 * widths[k] + widths[min(k + 1, len(widths) - 1)]) / 4
                for k in range(len(widths))
            ]
    left = [
        (p[0] - m[0] * w, p[1] - m[1] * w)
        for p, m, w in zip(spine[1:-1], directions, widths, strict=True)
    ]
    right = [
        (p[0] + m[0] * w, p[1] + m[1] * w)
        for p, m, w in zip(spine[1:-1], directions, widths, strict=True)
    ]
    return [base_a, *left, spine[-1], *reversed(right), base_b]


def _spike_tail(outline: list[Vertex], first: Point, tip: Point) -> tuple[int, Point, Point]:
    """Where a shout's tail leaves and ends: it is one more spike of the ring, a longer one,
    taking the place of the spike whose outward direction lies nearest the way the tail
    wants to go (no more than `SHOUT_CONE` radians off it), its base the spike's own, from
    the valley before it to the valley after. Returns the spike's index, the middle of
    that base and the tip."""
    want = (tip[0] - first[0], tip[1] - first[1])
    length = math.hypot(*want) or 1.0
    ahead = _atan2(want[1], want[0])
    best: tuple[float, int, float] | None = None
    for k in range(1, len(outline) - 1, 2):
        x, y = outline[k][1]
        # Only spikes on the side the tail heads to: below for a speaker, above for a
        # voice from the top.
        if (want[1] > 0 and y <= 0) or (want[1] < 0 and y >= 0):
            continue
        outward = _atan2(y, x)
        turn = (ahead - outward + math.pi) % TAU - math.pi
        if best is None or abs(turn) < best[0]:
            best = (abs(turn), k, outward + max(-SHOUT_CONE, min(SHOUT_CONE, turn)))
    if best is None:
        return -1, first, tip
    _, k, heading = best
    mid = _lerp(outline[k - 1][1], outline[(k + 1) % len(outline)][1], 0.5)
    return k, mid, (mid[0] + length * _cos(heading), mid[1] + length * _sin(heading))


def _tail_path(
    kind: str,
    base_a: Point,
    base_b: Point,
    tip: Point,
    half_width: float,
    bow: float = 0.0,
    seed: int = 0,
    size: float = 15.0,
) -> list[Point]:
    """The tail from `base_a` out to `tip` and back to `base_b`, as the type draws it.

    `straight` is a wedge. `curved` is a comma: both edges bend the same way, `bow` off
    the chord at the middle, and meet at the tip, so the tail tapers as it hooks. `snake`
    is Hergé's bolt smoothed (see `snake_spine`), `bolt` the same with angular joints and
    slightly curved fragments (`bolt_fragments`), `radio`'s the same bolt without the variation;
    `weak` a wedge whose edges carry one gentle wave.
    """
    foot = ((base_a[0] + base_b[0]) / 2, (base_a[1] + base_b[1]) / 2)
    axis = (tip[0] - foot[0], tip[1] - foot[1])
    length = math.hypot(*axis) or 1.0
    ux, uy = axis[0] / length, axis[1] / length
    nx, ny = -uy, ux

    def at(side: Point, t: float, bend: float) -> Point:
        p = _lerp(side, tip, t)
        return (p[0] + nx * bend, p[1] + ny * bend)

    if kind == "curved":
        steps = 10
        pull = (foot[0] + tip[0]) / 2 + nx * bow, (foot[1] + tip[1]) / 2 + ny * bow

        def edge(side: Point, t: float) -> Point:
            control = (pull[0] + (side[0] - foot[0]) / 2, pull[1] + (side[1] - foot[1]) / 2)
            u = 1 - t
            return (
                u * u * side[0] + 2 * u * t * control[0] + t * t * tip[0],
                u * u * side[1] + 2 * u * t * control[1] + t * t * tip[1],
            )

        left = [edge(base_a, k / steps) for k in range(1, steps)]
        right = [edge(base_b, k / steps) for k in range(steps - 1, 0, -1)]
        return [base_a, *left, tip, *right, base_b]
    if kind in ("snake", "radio"):
        spine = snake_spine(foot, tip, bow, seed if kind == "snake" else -1)
        if kind == "snake":
            # Drawn smooth, the S is flatter than the bolt it is made from, so its bends
            # are pushed out a little from the chord before they are rounded.
            spine = _smooth(_pushed(spine))
        width = half_width * 0.85
        if (base_a[0] - foot[0]) * nx + (base_a[1] - foot[1]) * ny > 0:
            return _bolt(spine, base_b, base_a, width, kind == "snake")[::-1]
        return _bolt(spine, base_a, base_b, width, kind == "snake")
    if kind == "bolt":
        fragments = bolt_fragments(foot, tip, bow, seed)
        spine = [fragments[0][0]] + [p for part in fragments for p in part[1:]]
        width = half_width * 0.85
        # The edges run parallel through the first fragment and the jog, then taper.
        hold = sum(_dist(p[0], p[-1]) for p in fragments[:2]) / (
            sum(_dist(p[0], p[-1]) for p in fragments) or 1.0
        )
        if (base_a[0] - foot[0]) * nx + (base_a[1] - foot[1]) * ny > 0:
            return _bolt(spine, base_b, base_a, width, hold=hold)[::-1]
        return _bolt(spine, base_a, base_b, width, hold=hold)
    if kind == "weak":
        # A thin wedge bowed a little, both edges carrying the same low wobble as the weak
        # outline (several small waves, in step, so the wedge stays a wedge).
        waves = max(2, round(length / (WEAK_WAVELENGTH * size)))
        steps = waves * 8
        pull = (foot[0] + tip[0]) / 2 + nx * bow, (foot[1] + tip[1]) / 2 + ny * bow

        def wobbly(side: Point, k: int) -> Point:
            t = k / steps
            control = (pull[0] + (side[0] - foot[0]) / 2, pull[1] + (side[1] - foot[1]) / 2)
            u = 1 - t
            lift = WEAK_WOBBLE * size * _sin(TAU * waves * t) * (1 - 0.5 * t)
            return (
                u * u * side[0] + 2 * u * t * control[0] + t * t * tip[0] + nx * lift,
                u * u * side[1] + 2 * u * t * control[1] + t * t * tip[1] + ny * lift,
            )

        left = [wobbly(base_a, k) for k in range(1, steps)]
        right = [wobbly(base_b, k) for k in range(steps - 1, 0, -1)]
        return [base_a, *left, tip, *right, base_b]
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


def _trail_circles(size: float, touching: bool) -> tuple[list[float], list[float]]:
    """A thought's trail before it is laid on a path: the circles' radii and how far each
    centre is from the first's. `touching` makes each circle tangent to the next; `apart`
    leaves a small gap of `TRAIL_GAP` of the smaller one's radius."""
    radii = [r * size for r in TRAIL_RADII]
    gap = 0.0 if touching else TRAIL_GAP
    centres = [0.0]
    for k in range(1, len(radii)):
        centres.append(centres[-1] + radii[k - 1] + radii[k] * (1 + gap))
    return centres, radii


def _trail_length(size: float, touching: bool) -> float:
    """How far a trail runs from the cloud's edge to its last circle's far side."""
    centres, radii = _trail_circles(size, touching)
    return radii[0] * (1 - TRAIL_INSET) + centres[-1] + radii[-1]


def _trail(
    edge: Point, end: Point, size: float, bow: float, touching: bool = False
) -> list[tuple[float, float, float]]:
    """A thought's trail: three circles shrinking along a gentle arc from the cloud's edge
    at `edge` toward `end`, `bow` off the chord.

    The first circle is the widest and sits partly inside the cloud's edge, so that it
    grows out of it; the others follow, close together or touching.
    """
    centres, radii = _trail_circles(size, touching)
    length = _dist(edge, end)
    ux, uy = (end[0] - edge[0]) / (length or 1.0), (end[1] - edge[1]) / (length or 1.0)
    first = (
        edge[0] + ux * radii[0] * (1 - TRAIL_INSET),
        edge[1] + uy * radii[0] * (1 - TRAIL_INSET),
    )
    span = centres[-1] or 1.0
    last = (first[0] + ux * span, first[1] + uy * span)
    pull = ((first[0] + last[0]) / 2 - uy * bow, (first[1] + last[1]) / 2 + ux * bow)

    def at(t: float) -> Point:
        u = 1 - t
        return (
            u * u * first[0] + 2 * u * t * pull[0] + t * t * last[0],
            u * u * first[1] + 2 * u * t * pull[1] + t * t * last[1],
        )

    out = [(first[0], first[1], radii[0])]
    t = 0.0
    for k in range(1, len(radii)):
        # The next circle sits on the arc exactly as far from the last as their gap says,
        # so that touching circles touch however the arc bends.
        wanted = centres[k] - centres[k - 1]
        low, high = t, 1.5
        for _ in range(30):
            mid = (low + high) / 2
            low, high = (
                (mid, high) if _dist(at(mid), (out[-1][0], out[-1][1])) < wanted else (low, mid)
            )
        t = high
        x, y = at(t)
        out.append((x, y, radii[k]))
    return out


def _attach(
    outline: list[Vertex], circle: tuple[float, float, float], theta: float
) -> list[Vertex] | None:
    """`outline` with `circle` grown out of its edge near `theta`: the outline's stretch
    inside the circle is replaced by the circle's outer arc. None if the two never cross."""
    cx, cy, radius = circle

    def outside(angle: float) -> bool:
        x, y = _hit(outline, angle)
        return math.hypot(x - cx, y - cy) >= radius

    def crossing(sign: float) -> float | None:
        step, angle = 0.01, 0.0
        while angle < 1.2:
            if outside(theta + sign * (angle + step)):
                low, high = angle, angle + step
                for _ in range(24):
                    mid = (low + high) / 2
                    low, high = (low, mid) if outside(theta + sign * mid) else (mid, high)
                return high
            angle += step
        return None

    before, after = crossing(-1.0), crossing(1.0)
    if before is None or after is None:
        return None
    one, two = _hit(outline, theta - before), _hit(outline, theta + after)
    first = _atan2(one[1] - cy, one[0] - cx)
    sweep = (_atan2(two[1] - cy, two[0] - cx) - first) % TAU
    if _cos(first + sweep / 2) * _cos(theta) + _sin(first + sweep / 2) * _sin(theta) < 0:
        sweep -= TAU
    arc = [
        (cx + radius * _cos(first + sweep * k / 16), cy + radius * _sin(first + sweep * k / 16))
        for k in range(17)
    ]
    return _cut(outline, theta + (after - before) / 2, (before + after) / 2, arc)


_BASES: dict[tuple[float, float, float, float, float, bool, bool, bool], list[Vertex]] = {}


def _base(shape: _Shape) -> list[Vertex]:
    """The smooth outline a balloon's tail is first reckoned from, kept for reuse."""
    key = (
        shape.a,
        shape.b,
        shape.corner,
        shape.notch,
        shape.n,
        shape.boxy,
        shape.notched,
        shape.square,
    )
    if key not in _BASES:
        _BASES[key] = _vertices(_body(shape, 160))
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

    def ends(self, shape: _Shape, target: Point, outline: list[Vertex]) -> tuple[Point, Point]:
        """Where a tail leaves a balloon and where it stops, both relative to its centre.

        With a speaker below, after Hergé, it leaves the bottom edge on the side away from
        the speaker and crosses diagonally toward them, at least `TAIL_LEAST_ANGLE` and at
        most `TAIL_MOST_ANGLE` degrees off the vertical; a voice from a side or the top
        leaves straight toward it. A tail is at most so long (`TAIL_LONGEST` balloon
        heights) and stops short of a speaker; a thought's trail is the length of its
        circles.
        """
        balloon = shape.balloon
        share = TAIL_LONGEST_TINTIN if self.document.balloon_style == "tintin" else TAIL_LONGEST
        shortest = TAIL_SHORTEST
        if balloon.type == "thought":
            share, shortest = max(share, 0.9), 0.65
        if not balloon.by:
            share = min(share, 0.7)
        tall = shape.b + (0.8 if balloon.type == "shout" else 0.4) * shape.reach
        longest = 2 * tall * share
        below = bool(balloon.by) and target[1] > 0.5 * shape.b
        if below:
            toward = (
                1.0
                if target[0] > 1.0
                else -1.0
                if target[0] < -1.0
                else (1.0 if shape.index % 2 else -1.0)
            )
            start = _bottom(outline, -toward * TAIL_OFFSET * shape.a)
        else:
            start = _hit(outline, _atan2(target[1], target[0]))
        gap = _dist(start, target)
        reach = min(TAIL_SHARE * gap, longest) if balloon.by else min(gap, longest)
        reach = max(reach, min(2 * tall * shortest, 0.8 * gap))
        if self.document.balloon_style == "tintin" and balloon.type not in ("thought", "shout"):
            reach *= TAIL_BOLT_TINTIN
        if balloon.type == "thought":
            reach = _trail_length(shape.size, self.document.balloon_trail == "touching")
        if below:
            dx, dy = target[0] - start[0], max(target[1] - start[1], 1.0)
            degrees = math.degrees(_atan2(abs(dx), dy))
            angle = math.radians(max(TAIL_LEAST_ANGLE, min(TAIL_MOST_ANGLE, degrees)))
            tip = (start[0] + toward * _sin(angle) * reach, start[1] + _cos(angle) * reach)
            return start, tip
        return start, _lerp(start, target, reach / gap if gap else 0.0)

    def half_tail(self, shape: _Shape) -> float:
        """A tail's half width at its base: thin, a tenth of the balloon's width kept between
        0.4 and 0.9 type sizes. A thought's is its first circle's radius."""
        if shape.balloon.type == "thought":
            return TRAIL_RADII[0] * shape.size
        if shape.balloon.type == "shout":
            # Drawn in the heavy stroke, a thinner base would close to a single line.
            return SHOUT_BASE * shape.size / 2
        if self.document.balloon_style == "tintin":
            return TAIL_BASE_TINTIN * shape.size / 2
        base = TAIL_BASE * 2 * shape.a
        return max(TAIL_BASE_LEAST * shape.size, min(base, TAIL_BASE_MOST * shape.size)) / 2

    def tail_style(self, shape: _Shape) -> str:
        """How the tail is drawn: `straight`, `curved` or `snake`, the type's own bolt or
        wavy one, or a thought's `trail` of circles."""
        kind, chosen = shape.balloon.type, shape.balloon.tail
        if kind == "thought":
            return "trail"
        if chosen == "straight" or kind == "shout":
            return "straight"
        if kind in ("weak", "radio"):
            return kind
        return chosen if chosen in ("snake", "bolt") else "curved"

    def bow(self, shape: _Shape, start: Point, tip: Point, target: Point) -> float:
        """How far a curved tail bows off its chord, signed: away from the side it travels to,
        so it leaves the balloon steeply and hooks toward its speaker. For a bolt, only the
        side its jog goes to; for a thought, how far its trail bows."""
        share = {
            "curved": TAIL_BOW,
            "snake": 1.0,
            "bolt": 1.0,
            "radio": 1.0,
            "weak": WEAK_BOW,
            "trail": TRAIL_BOW,
        }.get(self.tail_style(shape))
        if share is None:
            return 0.0
        length = _dist(start, tip)
        run = tip[0] - start[0]
        side = 1.0 if run > 1.0 else -1.0 if run < -1.0 else (1.0 if shape.index % 2 else -1.0)
        return side * share * length * (1.0 if tip[1] >= start[1] else -1.0)

    def spread(self, shape: _Shape, start: Point, tip: Point, target: Point) -> float:
        """How far past its half width a tail strays from its chord, for keeping clear."""
        style = self.tail_style(shape)
        if style in ("curved", "trail"):
            return abs(self.bow(shape, start, tip, target)) / 2
        if style in ("snake", "bolt", "radio"):
            return 0.12 * _dist(start, tip)
        if style == "weak":
            return abs(self.bow(shape, start, tip, target)) / 2 + WEAK_WOBBLE * shape.size
        return 0.0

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
        half = self.half_tail(last) + self.spread(last, start, end, (target[0], target[1]))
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
        if butted in ("left", "right"):
            # A butted balloon has one place; if its tail cannot keep clear there, refuse.
            fixed = group.wide / 2 * (1 - BUTT_CUT)
            x = fixed if butted == "left" else width - fixed
            if not self.clear(group, x, anchors):
                raise FitError(
                    f"balloon {last.index + 1} butted {butted} has its tail cross a balloon "
                    "before it: butt it on the other side, or leave `butted` out.",
                    pointer=f"/balloons/{last.index}/butted",
                )
            group.x = x
            return
        if balloon.by:
            preferred = columns[speaker_ids[balloon.by]]
        elif balloon.source == "left":
            preferred = low + 0.2 * width
        elif balloon.source == "right":
            preferred = high - 0.2 * width
        else:
            preferred = columns[len(columns) // 2]
        if balloon.by:
            # Lean toward the middle of the page, as the talkers do toward each other, so a
            # tail leaves on a diagonal; a lone speaker's balloons lean alternately.
            middle = width / 2
            lean = 1.0 if preferred < middle - 1 else -1.0 if preferred > middle + 1 else None
            if lean is None:
                lean = 1.0 if last.index % 2 else -1.0
            drop = anchors[balloon.by][1] - (group.tops[-1] + 2 * last.half_h)
            aside = TAIL_AIM * drop - TAIL_OFFSET * last.a
            preferred += lean * max(0.0, min(aside, LEAN_MOST * width))
        preferred = max(low, min(high, preferred))
        step = 4.0
        # Lazily, nearest first: the first clear place ends the search.
        offsets = (
            offset
            for k in range(int(width / step) + 1)
            for offset in ((0.0,) if k == 0 else (k * step, -k * step))
        )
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
        corners: tuple[Point, ...] = ((left, top), (right, top), (right, bottom), (left, bottom))
        if shape.notched:
            half_w, half_h = (right - left) / 2, (bottom - top) / 2
            # A corner against the frame (a caption butted into it) stays square.
            cut = (
                right < self.width - 0.5,
                left > 0.5,
                left > 0.5 and top > 0.5,
                right < self.width - 0.5 and top > 0.5,
            )
            corners = tuple(
                (cx + x, cy + y)
                for x, y in _notched(
                    half_w, half_h, min(shape.notch, 0.3 * min(half_w, half_h)), cut
                )
            )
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

        path: list[Point] | None = None
        segment: tuple[Point, Point] | None = None
        circles: list[tuple[float, float, float]] = []
        end_point: Point | None = None
        merged = False
        if target is not None:
            cx, cy = centres[-1]
            local = (target[0] - cx, target[1] - cy)
            first, tip = self.ends(last, local, outlines[-1])
            theta = _atan2(first[1], first[0])
            spike = -1
            if kind == "shout":
                spike, first, tip = _spike_tail(outlines[-1], first, tip)
                theta = _atan2(first[1], first[0])
            half = _atan2(half_tail, _radius(outlines[-1], theta))
            for _ in range(4):
                # Where the outline slants, a fixed angle spans more than the base asked.
                span = _dist(_hit(outlines[-1], theta - half), _hit(outlines[-1], theta + half))
                half *= min(2 * half_tail / span, 1.0) if span > 1e-6 else 1.0
            base_a = _hit(outlines[-1], theta - half)
            base_b = _hit(outlines[-1], theta + half)
            ring = outlines[-1]
            if kind == "shout" and spike >= 0:
                # The tail is one more spike of the ring, its base the valley before the
                # spike it replaces to the valley after, as wide as any other's.
                base_a = ring[spike - 1][1]
                base_b = ring[(spike + 1) % len(ring)][1]
            segment = ((first[0] + cx, first[1] + cy), (tip[0] + cx, tip[1] + cy))
            end_point = segment[1]
            bow = self.bow(last, first, tip, local)
            if kind == "thought":
                circles = _trail(
                    segment[0],
                    segment[1],
                    last.size,
                    bow,
                    self.document.balloon_trail == "touching",
                )
                end_point = (circles[-1][0], circles[-1][1])
                grown = _attach(
                    pieces[-1], (circles[0][0] - cx, circles[0][1] - cy, circles[0][2]), theta
                )
                if grown is not None:
                    pieces[-1] = grown
                    merged = True
            else:
                path = _tail_path(
                    self.tail_style(last),
                    base_a,
                    base_b,
                    tip,
                    half_tail,
                    bow,
                    last.index,
                    last.size,
                )
                if kind == "shout" and spike >= 0:
                    angle = ring[spike][0]
                    pieces[-1] = [
                        *ring[: spike - 1],
                        *((angle, p) for p in path),
                        *ring[spike + 2 :],
                    ]
                else:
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
        for ccx, ccy, radius in circles[1 if merged else 0 :]:
            self.primitives.append(
                Ellipse(theme.balloons.stroke, cx=ccx, cy=ccy, rx=radius, ry=radius)
            )
        if segment is not None and end_point is not None:
            margin = half_tail + self.spread(last, first, tip, local)
            self.tails.append(_Tail(segment[0], end_point, margin))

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
    widest = max(
        max(2 * shape.half_w, shape.label.width if shape.label else 0.0) for shape in cells
    )
    # Fewer to a row when the outlines are wider than the columns would be.
    while across > 1 and (page.width - 2 * pad) / across < widest + 2.0:
        across -= 1
    column = (page.width - 2 * pad) / across
    for shape in cells:
        if 2 * shape.half_w > page.width - 2 * pad:
            raise FitError(
                f"balloon {shape.index + 1} is wider than the drawing: break its text "
                "into fewer, longer lines, or give it `aspect` `wide`.",
                pointer=f"/balloons/{shape.index}/text",
            )
        if shape.label and shape.label.width > page.width - 2 * pad:
            raise FitError(
                f"balloon {shape.index + 1}'s label is wider than the drawing: shorten it, "
                "or make the drawing wider.",
                pointer=f"/balloons/{shape.index}/label",
            )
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
        entries.append((labelled(head, charset, pointer), text, note, pointer, ""))
    # Each balloon's longest word beside its own head; the widest of those names the width.
    needs = [
        (cells(word) + cells(head) + 1, word, pointer)
        for head, text, _, pointer, _ in entries
        for word in text.split()
    ]
    if needs:
        need, word, pointer = max(needs, key=lambda entry: entry[0])
        if need > width:
            raise too_wide(pointer, f"the word {word!r}", need, width)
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
