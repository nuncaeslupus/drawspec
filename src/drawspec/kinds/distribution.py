"""The `distribution` kind: named probability densities over one labelled axis.

A prior and a posterior, the tails a test rejects in, one standard deviation either side
of a mean. **The curves are the real densities, at one scale**, so the area under each is
the same and a narrower one is taller: that is the point of the prior-to-posterior
figure. The height has no numbers, because nobody reads a density's.

A curve is filled, faintly and each its own way, unless the document shades `regions`:
then those are what is filled. A name goes by its curve's peak, or down its side where
the peak is taken; a region's name goes inside it when it fits and otherwise above it on
a thin line.

The axis comes first, then each curve, region and mark in turn, each an item.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Final

from drawspec.charts import _ticks
from drawspec.errors import FitError
from drawspec.kinds.plotting import Page, Point, rounded
from drawspec.scene import Item, Path, Polygon, Scene
from drawspec.schema import Document
from drawspec.schema._maths import Density, Distribution
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme

#: The plot's height as a share of its width, and lengths in units.
ASPECT: Final = 0.42
TICK: Final = 5.0
GAP: Final = 5.0
MARK_RISE: Final = 14.0
"""How far a mark's line stands over the tallest curve."""

#: How many straight pieces a density is drawn in.
PIECES: Final = 240

#: How many standard deviations either side of its mean a normal curve is drawn to.
REACH: Final = 3.6
#: How far an exponential runs, in means.
TAIL: Final = 5.0


def density(curve: Density, x: float) -> float:
    """The density of `curve` at `x`."""
    if curve.shape == "normal":
        z = (x - curve.mean) / curve.sd
        return math.exp(-z * z / 2) / (curve.sd * math.sqrt(2 * math.pi))
    if curve.shape == "exponential":
        return math.exp(-x / curve.mean) / curve.mean if x >= 0 else 0.0
    if curve.shape == "uniform":
        return 1 / (curve.high - curve.low) if curve.low <= x <= curve.high else 0.0
    if not 0 <= x <= 1:
        return 0.0
    if x in (0.0, 1.0):  # a count of one is flat to its end; more falls to nothing there
        return (curve.b if x == 0 else curve.a) if (curve.a if x == 0 else curve.b) == 1 else 0.0
    whole = math.lgamma(curve.a + curve.b) - math.lgamma(curve.a) - math.lgamma(curve.b)
    return math.exp(whole + (curve.a - 1) * math.log(x) + (curve.b - 1) * math.log(1 - x))


def support(curve: Density) -> tuple[float, float]:
    """Where `curve` is worth drawing."""
    if curve.shape == "normal":
        return curve.mean - REACH * curve.sd, curve.mean + REACH * curve.sd
    if curve.shape == "exponential":
        return 0.0, TAIL * curve.mean
    return (curve.low, curve.high) if curve.shape == "uniform" else (0.0, 1.0)


def mode(curve: Density) -> float:
    """Where `curve` is highest."""
    if curve.shape == "normal":
        return curve.mean
    if curve.shape == "exponential":
        return 0.0
    if curve.shape == "uniform":
        return (curve.low + curve.high) / 2
    return (curve.a - 1) / (curve.a + curve.b - 2) if curve.a + curve.b > 2 else 0.5


def outline(curve: Density, low: float, high: float) -> list[Point]:
    """The curve from `low` to `high` as (x, density), upright where it leaps."""
    first, last = support(curve)
    leaps = curve.shape in ("uniform", "exponential")
    start, end = (max(low, first), min(high, last)) if curve.shape != "normal" else (low, high)
    if start >= end:
        return []
    count = 1 if curve.shape == "uniform" else PIECES
    xs = [start + (end - start) * i / count for i in range(count + 1)]
    if start < mode(curve) < end and count > 1:
        xs = sorted({*xs, mode(curve)})
    points = [(x, density(curve, x)) for x in xs]
    if leaps and start == first:
        points.insert(0, (start, 0.0))
    if curve.shape == "uniform" and end == last:
        points.append((end, 0.0))
    return points


def _span(content: Distribution) -> tuple[float, float]:
    """The axis's ends: the document's, or wide enough for every curve and mark."""
    ends = [support(curve) for curve in content.curves]
    low = min([first for first, _ in ends] + [mark.at for mark in content.marks])
    high = max([last for _, last in ends] + [mark.at for mark in content.marks])
    if any(curve.shape == "uniform" for curve in content.curves):
        low, high = low - (high - low) * 0.12, high + (high - low) * 0.12
    low = low if content.low is None else content.low
    high = high if content.high is None else content.high
    if low >= high:
        raise FitError(f"the axis runs from {low:g} to {high:g}, which leaves out every curve.")
    return low, high


def distribution_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as densities over one axis."""
    assert document.distribution is not None  # noqa: S101 - type narrowing only
    content = document.distribution
    page = Page(document, theme, measurer)
    unit = page.unit
    low, high = _span(content)
    pad = 14 * unit  # half a tick's number stands past each end
    left, right = pad, page.width - pad
    base = 0.0
    rise = (right - left) * ASPECT
    curves = [outline(curve, low, high) for curve in content.curves]
    for index, points in enumerate(curves):
        if not points or max(y for _, y in points) <= 0:
            raise FitError(
                f"curve {index + 1} has nothing between {low:g} and {high:g}: widen the axis."
            )
    peak = max(y for points in curves for _, y in points)
    if any(max(y for _, y in points) < peak * 0.03 for points in curves):
        raise FitError(
            "one curve is more than thirty times as tall as another, which lies flat on the "
            "axis beside it. Draw them apart, or change the narrow one's `sd`."
        )

    def at(point: Point) -> Point:
        return (
            left + (point[0] - low) / (high - low) * (right - left),
            base - point[1] / peak * rise,
        )

    _axis(page, content.label, low, high, left, right)
    drawn = [rounded(at(point) for point in points) for points in curves]
    for line in drawn:
        page.keep_off(line)
    crest = base - rise - MARK_RISE * unit
    stems = [
        rounded([at((mark.at, 0.0)), (at((mark.at, 0.0))[0], crest)])
        for mark in content.marks
        if low <= mark.at <= high
    ]
    for stem in stems:
        page.keep_off(stem)

    for index, (curve, line) in enumerate(zip(content.curves, drawn, strict=True)):
        item = Item.entry("curve", curve.id or index)
        if not content.regions:
            _fill(page, line, index, item)
        page.add(Path("flow", points=line), item=item)
        if curve.text:
            others = [other for other in drawn if other is not line]
            places = list(_beside(line, unit))
            # Off the other curves' ground first: a word over a pattern is harder to read.
            places.sort(key=lambda place: any(_under(place, other) for other in others))
            page.place(curve.text, places, f"the name {curve.text!r}", level="body", item=item)
    for index, region in enumerate(content.regions):
        curve = content.curves[region.of]
        first = low if region.low is None else max(low, region.low)
        last = high if region.high is None else min(high, region.high)
        part = [at(point) for point in outline(curve, first, last)] if first < last else []
        if len(part) < 2:
            raise FitError(f"region {index + 1} has nothing under its curve between its ends.")
        item = Item.entry("region", region.id or index)
        line = rounded(part)
        _fill(page, line, index, item)
        edges = [(x, y) for x, y in (line[0], line[-1]) if base - y > 1]
        for x, y in edges:
            page.add(Path("link", points=((x, base), (x, y))), item=item)
            page.keep_off([(x, base), (x, y)])
        if region.text:
            _region_name(page, region.text, line, item, index)
    held = [(i, m) for i, m in enumerate(content.marks) if low <= m.at <= high]
    for (index, mark), stem in zip(held, stems, strict=True):
        item = Item.entry("mark", mark.id or index)
        page.add(Path("aside", points=stem), item=item)
        if mark.text:
            x, y = stem[1]
            over = [
                (x, y - GAP * unit, "middle", "bottom"),
                (x + GAP * unit, y, "start", "top"),
                (x - GAP * unit, y, "end", "top"),
                (x, y - (GAP + 16) * unit, "middle", "bottom"),
            ]
            page.place(mark.text, over, f"the mark {mark.text!r}", item=item)
    return page.scene()


def _axis(page: Page, label: str, low: float, high: float, left: float, right: float) -> None:
    unit = page.unit
    page.add(Path("flow", points=((left, 0.0), (right, 0.0))))
    page.keep_off([(left, 0.0), (right, 0.0)])
    bottom = TICK * unit
    for value, words in _ticks(low, high):
        x = round(left + (value - low) / (high - low) * (right - left), 3)
        page.add(Path("link", points=((x, 0.0), (x, TICK * unit))))
        box = page.write(words, x, (TICK + 2) * unit, up="top")
        bottom = max(bottom, box[3])
    if label:
        page.write(label, (left + right) / 2, bottom + GAP * unit, up="top", level="body")


def _fill(page: Page, line: tuple[Point, ...], index: int, item: Item) -> None:
    mark = page.theme.mark
    fill = mark.fill_for(index)
    if fill == "none":
        return
    points = ((line[0][0], 0.0), *line, (line[-1][0], 0.0))
    page.add(
        Polygon(
            "step",
            points=points,
            fill=fill,
            fill_colour=mark.colour_for(index),
            region=True,
            grows_from=(points[0], points[-1]),
        ),
        item=item,
    )


def _beside(line: tuple[Point, ...], unit: float) -> Iterator[tuple[float, float, str, str]]:
    """Places for a curve's name: over its peak, then down its two sides."""
    gap = GAP * unit
    top = min(range(len(line)), key=lambda i: (line[i][1], abs(i - len(line) / 2)))
    if line[0][1] == line[-1][1] == 0 and len(line) == 4:  # a uniform: over its middle
        x = (line[1][0] + line[2][0]) / 2
        yield x, line[1][1] - gap, "middle", "bottom"
    x, y = line[top]
    yield x, y - gap, "middle", "bottom"
    for share in (0.95, 0.85, 0.7, 0.55, 0.4, 0.25):
        for side in (1, -1):
            index = top
            while 0 <= index + side < len(line) and line[index][1] < y * share:
                index += side
            yield (
                line[index][0] + side * gap * 1.5,
                line[index][1],
                "start" if side > 0 else "end",
                "bottom",
            )


def _under(place: tuple[float, float, str, str], line: tuple[Point, ...]) -> bool:
    """Whether a name put at `place` stands on the ground under `line`."""
    x, y = place[0], place[1]
    return any(abs(px - x) < 12 and py < y for px, py in line)


def _region_name(page: Page, words: str, line: tuple[Point, ...], item: Item, index: int) -> None:
    """Inside the region over its fill, or above the curve on a thin leader."""
    unit = page.unit
    total = sum(-y for _, y in line)
    x = sum(-px * py for px, py in line) / total if total else line[len(line) // 2][0]
    height = -min(line, key=lambda point: abs(point[0] - x))[1]
    block = page.block(words, page.width * 0.25)
    solid = page.theme.mark.fill_for(index) in ("none", "solid")
    if solid:
        inside = (x - block.width / 2, -height / 2 - block.height / 2)
        box = (*inside, inside[0] + block.width, inside[1] + block.height)
        if page.clear(box):
            page.write(block, x, -height / 2, item=item)
            return
    foot = (x, -height / 2)
    for reach in range(1, 16):
        for lean in (0.0, 1.0, -1.0, 2.0, -2.0):
            tip = (x + lean * 14 * unit, -height - (GAP + 11 * reach) * unit)
            box = (
                tip[0] - block.width / 2,
                tip[1] - block.height,
                tip[0] + block.width / 2,
                tip[1],
            )
            if page.clear(box, 4.0) and box[0] >= 0 and box[2] <= page.width:
                page.add(
                    Path("link", points=rounded([foot, (tip[0], tip[1] + 2 * unit)])), item=item
                )
                page.keep_off([foot, tip])
                page.write(block, tip[0], tip[1], up="bottom", item=item)
                return
    raise FitError(f"the region's name {words!r} finds no clear place. Shorten it.")
