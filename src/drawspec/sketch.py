"""The drawing maths of the sketch look: one rough line per stroke, by hand.

Pure functions of points and a seeded generator: nothing here knows about a
scene, a theme or SVG beyond path data. `drawspec.emit` calls them when the
theme's `[sketch]` is on (see docs/proposals/sketch.md for every choice made
here and the mockup rounds behind it).

**Reproducible.** Every primitive gets its own generator from `rng`, seeded by a
SHA-256 of the drawing's seed and the primitive itself, so the same seed draws
byte-identical lines in CPython and in Pyodide (no `hash()`, which is salted per
process), and adding a node leaves every other wobble where it was.

**One line, not two.** A stroke is resampled every `STEP` units, pushed sideways
by two slow sines and a sag along its length, and drawn as one Catmull-Rom curve
whose ends over- or undershoot a little, so box corners cross the way a pen's
do. Now and then part of it is gone over again (`repass`), which reads as more
pen pressure rather than as a second line.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Sequence
from itertools import pairwise
from typing import Final

Point = tuple[float, float]

#: Units between the points a stroke is resampled at.
STEP: Final = 9.0

#: A corner turning by less than this joins its two segments into one stroke: an
#: arc drawn as many short segments (a pie's rim) is one stroke, long enough to be
#: gone over again, and a box's 90° corners still cross.
MERGE_TURN: Final = math.radians(30)

#: How far past its end an axis-aligned stroke may run, per unit of roughness.
OVERSHOOT: Final = 2.0

#: How far sideways a stroke may stray, per unit of roughness (noise plus sag).
WANDER: Final = 1.0

#: A stroke at least this wide is bold (terminals, emphasis, mind-map branches):
#: gone over no more often than any other, and with less drift.
BOLD: Final = 2.2

#: The most a re-pass drifts from its stroke, and the rare wider one that shows.
REPASS_DRIFT: Final = 1.3
REPASS_WIDE: Final = 1.4

#: Coordinates are written to this many decimals.
PRECISION: Final = 2


def rng(seed: int, *parts: object) -> random.Random:
    """A generator for one primitive: the drawing's seed and the primitive's identity.

    `parts` is hashed through `repr`, with every float rounded to the thousandth
    the SVG is written in first: Pyodide's libm can differ from CPython's in a
    float's last bit, and an unrounded `repr` would then seed a different drawing.
    """
    digest = hashlib.sha256(repr((seed, _settled(parts))).encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))  # noqa: S311 (drawing, not secrets)


def _settled(value: object) -> object:
    """`value` with its floats rounded to 3 places, through tuples and lists."""
    if isinstance(value, float):
        return round(value, 3) + 0.0  # `+ 0.0` turns -0.0 into 0.0
    if isinstance(value, tuple | list):
        return tuple(_settled(item) for item in value)
    return value


def max_displacement(roughness: float) -> float:
    """The farthest a rough line (re-passes aside) strays from the exact one."""
    return math.hypot(OVERSHOOT * roughness, WANDER * roughness)


def max_reach(roughness: float) -> float:
    """How far ink may reach past the exact drawing: a line and a re-pass on it, or
    a painted edge, whichever is further."""
    return max(max_displacement(roughness) + REPASS_WIDE, PAINT_MAX)


# ---------------------------------------------------------------------------
# Small vector helpers
# ---------------------------------------------------------------------------


def _length(points: Sequence[Point]) -> float:
    return sum(math.dist(a, b) for a, b in pairwise(points))


def _unit(a: Point, b: Point) -> Point:
    d = math.dist(a, b)
    if d == 0:
        return (1.0, 0.0)
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d)


def _turn(a: Point, b: Point, c: Point) -> float:
    """The angle the path turns by at `b`, 0 for straight on."""
    u, v = _unit(a, b), _unit(b, c)
    dot = max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1]))
    return math.acos(dot)


def _dedupe(points: Sequence[Point]) -> list[Point]:
    kept: list[Point] = []
    for point in points:
        if not kept or math.dist(kept[-1], point) > 1e-6:
            kept.append(point)
    return kept


# ---------------------------------------------------------------------------
# Strokes
# ---------------------------------------------------------------------------


def strokes(points: Sequence[Point], *, closed: bool, split: bool = True) -> list[list[Point]]:
    """The strokes a hand would draw `points` in.

    A closed figure splits at every corner turning by `MERGE_TURN` or more, so
    each side is its own stroke and the corners cross; between them, segments
    that turn less (an arc) stay one stroke. `split=False` keeps an open path one
    continuous line through its corners, as an edge route is drawn. A closed
    figure with no sharp corner is one stroke that comes back to its start.
    """
    pts = _dedupe(points)
    if closed and len(pts) > 2 and math.dist(pts[0], pts[-1]) < 1e-6:
        pts = pts[:-1]
    if len(pts) < 2:
        return []
    if not closed:
        if not split:
            return [pts]
        corners = [
            i for i in range(1, len(pts) - 1) if _turn(pts[i - 1], pts[i], pts[i + 1]) >= MERGE_TURN
        ]
        cuts = [0, *corners, len(pts) - 1]
        return [pts[a : b + 1] for a, b in pairwise(cuts)]
    count = len(pts)
    corners = [
        i for i in range(count) if _turn(pts[i - 1], pts[i], pts[(i + 1) % count]) >= MERGE_TURN
    ]
    if not corners:
        return [[*pts, pts[0]]]
    runs = []
    for index, start in enumerate(corners):
        end = corners[(index + 1) % len(corners)]
        span = (end - start) % count or count
        runs.append([pts[(start + step) % count] for step in range(span + 1)])
    return runs


def _resample(
    run: Sequence[Point], step: float = STEP
) -> tuple[list[Point], list[Point], list[float]]:
    """Points every `STEP` units or less, keeping every vertex; their normals and
    their distance along the run."""
    points: list[Point] = [run[0]]
    normals: list[Point] = []
    along = [0.0]
    for a, b in pairwise(run):
        d = math.dist(a, b)
        pieces = max(1, math.ceil(d / step))
        for piece in range(1, pieces + 1):
            t = piece / pieces
            points.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            along.append(along[-1] + d / pieces)
    for index in range(len(points)):
        before = points[max(0, index - 1)]
        after = points[min(len(points) - 1, index + 1)]
        ux, uy = _unit(before, after)
        normals.append((-uy, ux))
    return points, normals, along


def _axis_aligned(a: Point, b: Point) -> bool:
    ux, uy = _unit(a, b)
    return min(abs(ux), abs(uy)) < math.sin(math.radians(5))


def rough_stroke(run: Sequence[Point], roughness: float, rand: random.Random) -> list[Point]:
    """One stroke along `run`, wobbling and over- or undershooting its ends.

    Sideways it strays by two slow sines plus a sag, together at most `WANDER`
    times the roughness, scaled down on a short stroke so an arrow's tick stays
    a tick. Each end runs past or stops short of its point along the stroke by
    up to `OVERSHOOT` times the roughness, a third of that on a diagonal, so a
    diamond's points stay crisp.
    """
    points, normals, along = _resample(run)
    total = along[-1]
    if total == 0 or roughness == 0:
        return list(points)
    short = min(1.0, total / 50)
    amplitude = 0.6 * roughness * short
    sag = rand.uniform(-0.4, 0.4) * roughness * short
    waves = (
        (
            rand.uniform(0.6, 1.0),
            max(0.5, total / 160) * rand.uniform(0.7, 1.3),
            rand.uniform(0, math.tau),
        ),
        (
            rand.uniform(0.0, 0.4),
            max(1.0, total / 70) * rand.uniform(0.7, 1.3),
            rand.uniform(0, math.tau),
        ),
    )
    out: list[Point] = []
    for (x, y), (nx, ny), s in zip(points, normals, along, strict=True):
        t = s / total
        wobble = sum(
            weight * math.sin(math.tau * cycles * t + phase) for weight, cycles, phase in waves
        )
        offset = amplitude * wobble / 1.4 + sag * math.sin(math.pi * t)
        out.append((x + nx * offset, y + ny * offset))
    reach = OVERSHOOT * roughness * min(1.0, total / 30)
    ends = ((1, 0, run[0], run[1]), (-2, -1, run[-2], run[-1]))
    for inner, outer, first, second in ends:
        a, b = out[inner], out[outer]
        scale = reach if _axis_aligned(first, second) else reach / 3
        ux, uy = _unit(a, b)
        extra = rand.uniform(-0.3, 1.0) * scale
        out[outer] = (b[0] + ux * extra, b[1] + uy * extra)
    return out


def rough_loop(
    cx: float, cy: float, rx: float, ry: float, roughness: float, rand: random.Random
) -> list[Point]:
    """An ellipse as one hand-drawn loop that runs a little past its start.

    A small circle (a state dot's ring, a port) is drawn lopsided, as a quick
    hand circle is: its two radii and its tilt each a little off.
    """
    if roughness == 0:
        count = max(12, math.ceil(math.tau * max(rx, ry) / STEP))
        return [
            (cx + rx * math.cos(math.tau * i / count), cy + ry * math.sin(math.tau * i / count))
            for i in range(count + 1)
        ]
    if max(rx, ry) < 12:
        rx *= 1 + rand.uniform(-0.12, 0.12)
        ry *= 1 + rand.uniform(-0.12, 0.12)
    # Tilted by at most half a roughness at the far end, so a long flat ellipse
    # stays inside the reach `max_reach` allows.
    tilt = rand.uniform(-1, 1) * min(0.15, 0.5 * roughness / max(rx, ry))
    start = rand.uniform(0, math.tau)
    overrun = rand.uniform(0.15, 0.4)
    sweep = math.tau + overrun
    count = max(14, math.ceil(sweep * max(rx, ry) / STEP))
    amplitude = 0.5 * roughness * min(1.0, max(rx, ry) / 20)
    drift = rand.uniform(-1.0, 1.0) * roughness * min(1.0, max(rx, ry) / 20)
    phase, cycles = rand.uniform(0, math.tau), rand.choice((2, 3))
    cos_t, sin_t = math.cos(tilt), math.sin(tilt)
    out: list[Point] = []
    for i in range(count + 1):
        t = i / count
        angle = start + sweep * t
        radial = amplitude * math.sin(cycles * angle + phase) + drift * t
        px = (rx + radial) * math.cos(angle)
        py = (ry + radial) * math.sin(angle)
        out.append((cx + px * cos_t - py * sin_t, cy + px * sin_t + py * cos_t))
    return out


def _at(points: Sequence[Point], along: Sequence[float], target: float) -> Point:
    """The point `target` units along a polyline whose vertices lie at `along`."""
    for index in range(1, len(points)):
        if along[index] >= target:
            a, b = points[index - 1], points[index]
            d = along[index] - along[index - 1]
            t = (target - along[index - 1]) / d if d else 0.0
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    return points[-1]


def _slice(points: Sequence[Point], start: float, end: float) -> list[Point]:
    """The part of a polyline from `start` to `end` units along it."""
    along = [0.0]
    for a, b in pairwise(points):
        along.append(along[-1] + math.dist(a, b))
    inner = [p for p, s in zip(points, along, strict=True) if start < s < end]
    return _dedupe([_at(points, along, start), *inner, _at(points, along, end)])


def repass(
    stroke: Sequence[Point],
    width: float,
    chance: float,
    minimum: float,
    rand: random.Random,
) -> list[Point] | None:
    """Part of `stroke` gone over again, or None.

    With probability `chance`, a stretch of 35 to 70 % of the stroke is drawn again,
    drifting to one side in the middle by up to 0.8 stroke widths (never more
    than `REPASS_DRIFT`), so it reads as a wider line; one in sixteen drifts
    `REPASS_WIDE` and shows as a second stroke. A bold stroke drifts at most half
    its width and never the wide way. Strokes under `minimum` units never get one.
    """
    total = _length(stroke)
    roll, frac, where, wide, size, side = (rand.random() for _ in range(6))
    if total < minimum or roll >= chance:
        return None
    span = total * (0.35 + 0.35 * frac)
    begin = (total - span) * where
    if width >= BOLD:
        drift = min(width / 2, REPASS_DRIFT) * (0.5 + 0.5 * size)
    elif wide < 1 / 16:
        drift = REPASS_WIDE
    else:
        drift = min(0.8 * width, REPASS_DRIFT) * (0.5 + 0.5 * size)
    drift *= 1 if side < 0.5 else -1
    piece = _slice(stroke, begin, begin + span)
    if len(piece) < 2:
        return None
    length = _length(piece)
    out: list[Point] = []
    walked = 0.0
    for index, point in enumerate(piece):
        if index:
            walked += math.dist(piece[index - 1], point)
        before = piece[max(0, index - 1)]
        after = piece[min(len(piece) - 1, index + 1)]
        ux, uy = _unit(before, after)
        offset = drift * math.sin(math.pi * walked / length) if length else 0.0
        out.append((point[0] - uy * offset, point[1] + ux * offset))
    return out


def ink_outline(stroke: Sequence[Point], width: float, rand: random.Random) -> list[Point]:
    """The outline of `stroke` drawn with a pen whose pressure swells and eases.

    The half-width runs from about 0.6 to 1.4 of the stroke's along a slow wave,
    tapering at both ends; the result is closed, to be filled, not stroked.
    """
    points = _dedupe(stroke)
    if len(points) < 2:
        return list(points)
    total = _length(points)
    phase, cycles = rand.uniform(0, math.tau), max(0.6, total / 120) * rand.uniform(0.8, 1.2)
    left: list[Point] = []
    right: list[Point] = []
    walked = 0.0
    for index, point in enumerate(points):
        if index:
            walked += math.dist(points[index - 1], point)
        t = walked / total if total else 0.0
        before = points[max(0, index - 1)]
        after = points[min(len(points) - 1, index + 1)]
        ux, uy = _unit(before, after)
        taper = min(1.0, 0.35 + 3 * min(t, 1 - t))
        half = width / 2 * (1 + 0.4 * math.sin(math.tau * cycles * t + phase)) * taper
        left.append((point[0] - uy * half, point[1] + ux * half))
        right.append((point[0] + uy * half, point[1] - ux * half))
    return [*left, *reversed(right)]


def dot_scribble(
    cx: float, cy: float, radius: float, rand: random.Random
) -> tuple[list[Point], float]:
    """A filled dot as a hand fills one: a quick spiral scribble, and its pen width.

    The pen is about half the radius wide; the spiral is slightly squashed and
    lopsided, from the rim in to the centre.
    """
    pen = radius * 0.5
    outer = max(radius - pen / 2, pen / 2)
    turns = rand.uniform(2.2, 2.8)
    squash = rand.uniform(0.85, 1.0)
    tilt = rand.uniform(0, math.pi)
    start = rand.uniform(0, math.tau)
    lean = rand.uniform(-0.08, 0.08) * radius
    count = max(16, math.ceil(turns * 24))
    cos_t, sin_t = math.cos(tilt), math.sin(tilt)
    out: list[Point] = []
    for i in range(count + 1):
        t = i / count
        angle = start + math.tau * turns * t
        r = outer * (1 - t) ** 0.8
        px, py = r * math.cos(angle) + lean * t, r * squash * math.sin(angle)
        out.append((cx + px * cos_t - py * sin_t, cy + px * sin_t + py * cos_t))
    return out, pen


# ---------------------------------------------------------------------------
# Fills
# ---------------------------------------------------------------------------

#: Hachure runs down to the right (in SVG's y-down coordinates), the other way
#: from the `hatch` pattern's strokes, so a hachured solid and a hatched mark
#: still differ in greyscale.
HACHURE_ANGLE: Final = math.radians(41)

#: Shapes whose smaller side is at most this are never hachured: painted instead.
HACHURE_MIN: Final = 14.0

#: Units between the points a painted edge is resampled at.
PAINT_STEP: Final = 2.5

#: Interior angles sharper than this (a thin pie slice's tip) fade the paint's
#: displacement out, so it makes no spike or notch there.
PAINT_SHARP: Final = math.radians(72)

#: The most a painted edge strays from the outline, in units.
PAINT_MAX: Final = 4.5


def paint_amount(width: float, height: float) -> float:
    """How far a painted edge may stray: 9 % of the smaller side plus 1.2, at most 4.5."""
    return min(PAINT_MAX, 0.09 * min(width, height) + 1.2)


def _signed_area(polygon: Sequence[Point]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in pairwise([*polygon, polygon[0]])) / 2


def hachure(
    polygon: Sequence[Point], gap: float, roughness: float, rand: random.Random
) -> list[list[Point]]:
    """Loose parallel strokes across `polygon`, each running a little past it.

    Scan lines at `HACHURE_ANGLE`, `gap` apart, clipped to the polygon (even-odd),
    each end running past the outline by up to about a unit and a half, then
    drawn as rough strokes at half the roughness.
    """
    pts = _dedupe(polygon)
    if len(pts) < 3:
        return []
    cos_a, sin_a = math.cos(-HACHURE_ANGLE), math.sin(-HACHURE_ANGLE)
    turned = [(x * cos_a - y * sin_a, x * sin_a + y * cos_a) for x, y in pts]
    low = min(y for _, y in turned)
    high = max(y for _, y in turned)
    lines: list[list[Point]] = []
    y = low + gap * rand.uniform(0.3, 0.7)
    while y < high:
        crossings = sorted(
            a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            for a, b in pairwise([*turned, turned[0]])
            if (a[1] <= y < b[1]) or (b[1] <= y < a[1])
        )
        for start, end in zip(crossings[::2], crossings[1::2], strict=False):
            start -= rand.uniform(-0.3, 1.5)
            end += rand.uniform(-0.3, 1.5)
            if end - start < 1:
                continue
            line = [(start, y), (end, y)]
            lines.append([(px * cos_a + py * sin_a, -px * sin_a + py * cos_a) for px, py in line])
        y += gap * rand.uniform(0.85, 1.15)
    if not lines:
        # A gap wider than the shape still leaves one stroke through its middle.
        middle = (low + high) / 2
        crossings = sorted(
            a[0] + (middle - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            for a, b in pairwise([*turned, turned[0]])
            if (a[1] <= middle < b[1]) or (b[1] <= middle < a[1])
        )
        if len(crossings) >= 2:
            line = [(crossings[0], middle), (crossings[-1], middle)]
            lines.append([(px * cos_a + py * sin_a, -px * sin_a + py * cos_a) for px, py in line])
    return [rough_stroke(line, roughness / 2, rand) for line in lines]


def painted(polygon: Sequence[Point], amount: float, rand: random.Random) -> list[Point]:
    """`polygon`'s outline as a hand paints up to it: wrong over long stretches.

    Resampled every `PAINT_STEP` units and pushed along its normal by two slow
    waves (one to four periods round the whole outline), a little of a faster
    one and a trace of noise, balanced so it spills about as often as it misses.
    Near a corner sharper than `PAINT_SHARP` the push fades out over four
    amounts, so there is no spike.
    """
    pts = _dedupe(polygon)
    if len(pts) > 2 and math.dist(pts[0], pts[-1]) < 1e-6:
        pts = pts[:-1]
    if len(pts) < 3 or amount <= 0:
        return list(pts)
    count = len(pts)
    outward = 1.0 if _signed_area(pts) > 0 else -1.0
    sharp = [
        pts[i]
        for i in range(count)
        if math.pi - _turn(pts[i - 1], pts[i], pts[(i + 1) % count]) < PAINT_SHARP
    ]
    ring = [*pts, pts[0]]
    samples, _, along = _resample(ring, PAINT_STEP)
    samples, along = samples[:-1], along[:-1]
    total = _length(ring)
    waves = (
        (0.55, rand.randint(1, 2), rand.uniform(0, math.tau)),
        (0.3, rand.randint(2, 4), rand.uniform(0, math.tau)),
        (0.15, rand.randint(7, 11), rand.uniform(0, math.tau)),
    )
    out: list[Point] = []
    size = len(samples)
    for index, ((x, y), s) in enumerate(zip(samples, along, strict=True)):
        before, after = samples[index - 1], samples[(index + 1) % size]
        ux, uy = _unit(before, after)
        t = s / total
        push = sum(w * math.sin(math.tau * k * t + phase) for w, k, phase in waves)
        push += rand.uniform(-0.08, 0.08)
        fade = min((math.dist((x, y), corner) / (4 * amount) for corner in sharp), default=1.0)
        offset = amount * max(-1.0, min(1.0, push)) * min(1.0, fade)
        # The normal (uy, -ux) points out of a counter-clockwise outline in y-down.
        out.append((x + uy * offset * outward, y - ux * offset * outward))
    return out


# ---------------------------------------------------------------------------
# Path data
# ---------------------------------------------------------------------------


def _number(value: float) -> str:
    text = f"{value:.{PRECISION}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _pair(point: Point) -> str:
    return f"{_number(point[0])} {_number(point[1])}"


def path_data(points: Sequence[Point], *, closed: bool = False) -> str:
    """`points` as one smooth curve (Catmull-Rom as cubic Béziers), for a `d`."""
    pts = _dedupe(points)
    if len(pts) < 2:
        return f"M {_pair(pts[0])}" if pts else ""
    if len(pts) == 2:
        return f"M {_pair(pts[0])} L {_pair(pts[1])}" + (" Z" if closed else "")
    count = len(pts)
    parts = [f"M {_pair(pts[0])}"]
    segments = count if closed else count - 1
    for i in range(segments):
        if closed:
            p0, p1, p2, p3 = (pts[(i + k) % count] for k in (-1, 0, 1, 2))
        else:
            p0 = pts[max(0, i - 1)]
            p1, p2 = pts[i], pts[i + 1]
            p3 = pts[min(count - 1, i + 2)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        parts.append(f"C {_pair(c1)} {_pair(c2)} {_pair(p2)}")
    if closed:
        parts.append("Z")
    return " ".join(parts)


__all__ = [
    "BOLD",
    "HACHURE_ANGLE",
    "HACHURE_MIN",
    "MERGE_TURN",
    "STEP",
    "Point",
    "dot_scribble",
    "hachure",
    "ink_outline",
    "max_displacement",
    "max_reach",
    "paint_amount",
    "painted",
    "path_data",
    "repass",
    "rng",
    "rough_loop",
    "rough_stroke",
    "strokes",
]
