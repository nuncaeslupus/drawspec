"""The `chart` kind: scales, ticks, axis labels, series and point labels.

A third rendering family, sharing only the theme and text measurement with the
others. It is here rather than in `kinds/` because it has nothing else in common
with them — no boxes, no roles resolving to shapes, no layout.

It is also the kind the source corpus did worst, and the four things it did worst
are the four things this file is organised around:

**An unlabelled axis cannot be read.** That is a validation error, and it is
already one: the document schema makes `label` required on both axes, so the
refusal happens at parse time with a JSON pointer rather than here. This module
gets to assume both labels exist.

**Marked points land on the line.** A marker is drawn at the same coordinate the
path passes through, computed once and used for both, so they cannot drift apart.

**Point labels cross neither the curve nor the plot edge.** Each label is tried in
eight positions — above, below, left, right and the four diagonals — and takes the
first that keeps clear daylight from every series path and sits inside the plot.
When any point in a series has no clear position, that series gets *no* point
labels — all or nothing.

That last rule is a judgement, so here is the reasoning. Labelling only the points
that happen to have room looks arbitrary, and refusing the whole render is
disproportionate: an ordinary four-point rising series has no clean spot for the
label at its top-right corner, because the line arrives there steeply. Dropping
the series' labels costs nothing a reader needs — the markers show the points and
the axes give the values — while a label on the curve is the failure this kind
exists to prevent.

**Text orientation is decided and constant.** The vertical axis label is rotated,
the horizontal one is not, in every chart. Neither is a per-diagram choice.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import pairwise
from typing import Final

from drawspec.errors import DrawspecError, FitError
from drawspec.legend import entries_for, height_of, primitives_for
from drawspec.scene import (
    Ellipse,
    Item,
    Path,
    Polygon,
    Primitive,
    Scene,
    TextRun,
    centred_lines,
    tag_since,
    tagged,
)
from drawspec.schema import Axis, Document, Position, Series
from drawspec.text.measure import Extents, TextMeasurer
from drawspec.text.wrap import TextBlock, wrap
from drawspec.theme import Theme

#: Axis lines and tick marks are plain connectors — no direction, no head — which
#: is exactly what the `link` edge role means.
AXIS_ROLE: Final = "link"

#: The role chart furniture is tagged with. A `TextRun` takes no styling from its
#: role — its level and font decide how it is set — but every primitive must carry
#: a role the theme declares, and the theme has no role for "axis furniture".
FURNITURE_ROLE: Final = "step"

#: A chart's height as a fraction of its width, when the document does not say.
CHART_ASPECT: Final = 0.62

#: Roughly how many ticks to put on an axis. "Roughly", because the step is
#: rounded to a readable number afterwards and that changes the count.
TARGET_TICKS: Final = 5

#: Step sizes a reader can do arithmetic with, as multiples of a power of ten.
NICE_STEPS: Final = (1.0, 2.0, 2.5, 5.0, 10.0)

#: The radius of a point marker, as a fraction of the theme's edge head length.
MARKER_FRACTION: Final = 0.4

#: The furthest apart two samples along a segment may be when testing whether it
#: meets a label box. Smaller than the shortest side of a label set at the
#: theme's label size, so a sample cannot step over one.
SAMPLE_SPACING: Final = 4.0

#: How many segments each span between two waypoints is drawn with. Enough that
#: the polyline reads as a curve at the sizes drawspec draws at; a reader's
#: renderer gets the shape rather than a recipe for it.
CURVE_STEPS: Final = 16

#: A quadrant's height as a fraction of its width. Nearer square than a chart,
#: because the two directions are peers here — neither is "the" axis.
QUADRANT_ASPECT: Final = 0.8

#: How much room a quadrant leaves outside the values it holds, as a fraction of
#: their range. A point *on* the edge has half its label outside the plot.
QUADRANT_MARGIN: Final = 0.12

#: The role a quadrant's midlines are drawn in. `weak` — dashed, headless — so
#: they read as a division of the field rather than as two more axes.
DIVIDER_ROLE: Final = "weak"

#: How much daylight a label keeps from a line it must not sit on, and from
#: another label. Not-overlapping is not enough: at the sizes these are read at,
#: a descender a hair from a stroke reads as touching it.
LABEL_DAYLIGHT: Final = 2.0

#: How much room a chart leaves above the tallest value it holds, as a fraction
#: of the range, when the author has not pinned a maximum. A point *on* the top
#: edge has nowhere for its label: above is outside the plot and below crosses
#: the line, so the all-or-nothing rule drops the labels of the whole series —
#: and the series most likely to touch the top edge is the one going up, which
#: is usually the one the chart is about. Only the top: a bar has to stand on its
#: baseline, so the bottom of the range is not ours to move.
HEADROOM: Final = 0.08

#: How many passes the horizontal labels get to settle. Their height decides
#: where the plot ends, and the plot's end decides how much room they have; two
#: is enough for that to stop moving, and the third is the belt.
_LABEL_PASSES: Final = 3

#: How close two coordinates have to be before they count as the same one.
_TOLERANCE: Final = 1e-9

#: The most decimals a point label may carry. Past this the label is wider than
#: the room beside its own point, and values that close needed a different chart.
MAXIMUM_DECIMALS: Final = 3


@dataclass(frozen=True)
class Bar:
    """One drawn bar, and the value it stands for."""

    series: Series
    value: float
    box: tuple[float, float, float, float]
    """`(left, top, right, bottom)`, with `top` the edge away from the baseline."""

    stacked: bool
    """Whether something may be sitting on this bar's top edge."""


@dataclass(frozen=True)
class Marked:
    """The filled marks: the drawing, and where the bars in it landed."""

    primitives: tuple[Primitive, ...]
    bars: tuple[Bar, ...]


@dataclass(frozen=True)
class Scale:
    """A linear map from data values to one axis of the plot, in user units."""

    low: float
    high: float
    start: float
    end: float

    def to_pixels(self, value: float) -> float:
        if self.high == self.low:
            return (self.start + self.end) / 2
        fraction = (value - self.low) / (self.high - self.low)
        return self.start + (self.end - self.start) * fraction


def chart_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Render a `chart` document to a `Scene`.

    Raises:
        DrawspecError: `document.kind` is not `chart`, or it has no series.
        FitError: the plot, its labels, or a point label cannot fit.
    """
    if document.kind == "quadrant":
        return _quadrant(document, theme, measurer)
    if document.kind == "scatter":
        return _scatter(document, theme, measurer)
    if document.kind == "curve":
        return _curve(document, theme, measurer)
    if document.kind != "chart":
        raise DrawspecError(f"{document.kind!r} is not the chart kind")
    if not document.series:
        raise DrawspecError("a chart needs at least one series")
    horizontal, vertical = document.axes
    if vertical.categories:
        return _across_bars(document, theme, measurer)

    width = document.width if document.width else theme.canvas.width
    height = document.height if document.height else width * CHART_ASPECT

    label_size = theme.scale["label"]
    gap = theme.box.padding.top
    tick = theme.edge.head_length
    line = measurer.measure("0", theme.font.default, label_size)

    filled = tuple(item for item in document.series if item.mark in ("bar", "area"))
    across = _scale_for(horizontal, [point[0] for item in document.series for point in item.data])
    across = _bar_room(horizontal, across, document.series)
    up = _scale_for(
        vertical, _stacked_heights(document.series), include_zero=bool(filled), headroom=True
    )
    across_ticks = _named_ticks(horizontal) or _ticks(across.low, across.high)
    up_ticks = _named_ticks(vertical) or _ticks(up.low, up.high)

    # The gutters are measured, not guessed, and each one is the sum of the
    # things that go in it — in the order they go in it. Writing them any other
    # way is how the axis label ended up two units from the tick numbers while
    # the arithmetic said ten: the gutter reserved a gap the placement then spent
    # on the tick marks, and nothing compared the two.
    # What the fills stand for, and how much of the bottom edge saying so costs.
    # Measured before the plot is placed, because the legend is not an annotation
    # on a finished drawing — it takes room the plot then does not have.
    key = entries_for(
        [(item.name, item.role, item.mark in ("bar", "area")) for item in document.series],
        theme,
    )
    legend = height_of(key, theme, measurer, width)

    widest = _widest(up_ticks, theme, measurer, label_size)
    left = line.height + gap + widest + gap + tick
    top = line.height + gap

    # The labels under the horizontal axis, wrapped to the room they have. That
    # room depends on where the plot ends, which depends on how tall the labels
    # come out — so it settles rather than being computed in one go. Two passes
    # is the whole of it: the first assumes the tightest right gutter, the
    # second uses the width the wrapped labels actually want.
    across_labels = _band_labels(
        across_ticks, horizontal, width - left - line.height, theme, measurer
    )
    for _ in range(_LABEL_PASSES):
        right = max(_block_widest(across_labels) / 2, line.height)
        room = width - left - right
        settled = _band_labels(across_ticks, horizontal, room, theme, measurer)
        if settled == across_labels:
            break
        across_labels = settled
    right = max(_block_widest(across_labels) / 2, line.height)
    band = max((block.height for block in across_labels), default=line.height)
    bottom = tick + gap + band + _caption_band(line, gap) + legend

    plot_left, plot_right = left, width - right
    plot_top, plot_bottom = top, height - bottom
    if plot_right - plot_left <= 0 or plot_bottom - plot_top <= 0:
        raise FitError(
            f"a chart {width:.0f} x {height:.0f} has no room left for the plot once its "
            f"axis labels and ticks are measured. Give the diagram more width or "
            f"height, or shorten the axis labels."
        )

    across = Scale(across.low, across.high, plot_left, plot_right)
    up = Scale(up.low, up.high, plot_bottom, plot_top)

    paths = [
        tuple((across.to_pixels(x), up.to_pixels(y)) for x, y in series.data)
        for series in document.series
    ]
    baseline = up.to_pixels(min(max(0.0, up.low), up.high))

    marked = _filled_marks(document.series, paths, across, baseline, plot_left, plot_right, theme)

    # Filled marks go down first, then the axis furniture over them, then the
    # lines: a bar sits *on* the baseline, so the axis has to be the thing drawn
    # on top of the join or the bar's own edge stands in for it.
    primitives: list[Primitive] = [
        *marked.primitives,
        *_axes(plot_left, plot_right, plot_top, plot_bottom),
        *_tick_marks(across_ticks, up_ticks, across, up, plot_left, plot_bottom, theme),
        *_tick_labels(
            across_ticks,
            across_labels,
            up_ticks,
            across,
            up,
            plot_left,
            plot_bottom,
            theme,
            measurer,
            gap,
        ),
        *_axis_labels(
            horizontal,
            vertical,
            plot_left,
            plot_right,
            plot_top,
            plot_bottom,
            height - legend,
            theme,
            measurer,
            gap,
        ),
        *primitives_for(key, theme, measurer, left, height - legend, width - left),
    ]

    # Every value label already placed, as a box: a point label must not land on
    # a bar's number, nor on the number of a series drawn before it (#173).
    taken: list[tuple[float, float, float, float]] = []
    if document.values and marked.bars:
        bar_labels = _bar_labels(
            marked.bars,
            theme,
            measurer,
            plot_top,
            _point_decimals(tuple(item for item in document.series if item.mark == "bar")),
        )
        primitives.extend(bar_labels)
        taken.extend(
            _run_box(run, theme, measurer) for run in bar_labels if isinstance(run, TextRun)
        )

    lines = tuple(item for item in document.series if item.mark == "line")
    line_paths = [
        points for item, points in zip(document.series, paths, strict=True) if item.mark == "line"
    ]
    number_of = {id(item): index for index, item in enumerate(document.series)}
    for series, points in zip(lines, line_paths, strict=True):
        primitives.extend(_series(series, points, theme, number_of[id(series)]))
    if lines and document.values:
        decimals = _point_decimals(lines)
        for series, points in zip(lines, line_paths, strict=True):
            labels = _point_labels(
                series,
                points,
                # A point label dodges the filled marks as well as the
                # lines. When there is nowhere left, the series loses its
                # labels — which is the rule this kind already had for a
                # label with no clean spot, applied to a fuller plot.
                [*line_paths, *(_outline(mark) for mark in marked.primitives)],
                theme,
                measurer,
                plot_left,
                plot_right,
                plot_top,
                plot_bottom,
                decimals,
                taken,
            )
            primitives.extend(tagged(labels, _series_item(number_of[id(series)])))

    return Scene(
        width=width,
        height=height,
        primitives=tuple(primitives),
        title=document.title,
        description=document.description,
    )


def _run_box(
    run: TextRun, theme: Theme, measurer: TextMeasurer
) -> tuple[float, float, float, float]:
    """`(left, top, right, bottom)` of a label run, as `_label_box` draws it."""
    extents = measurer.measure(run.text, theme.font.default, theme.scale["label"])
    return _label_box(run.x, run.y, run.anchor, extents.width, extents.height, extents.width / 2)


# ---------------------------------------------------------------------------
# Scales and ticks
# ---------------------------------------------------------------------------


def _stacked_heights(series: tuple[Series, ...]) -> list[float]:
    """Every height the vertical scale has to reach, piles included.

    A stacked mark's top is the sum of its stack at that x, not its own value, so
    a scale measured from the raw numbers leaves the pile hanging outside the
    plot — two bars of 20 in one stack reach 40 against an axis that stops at 20,
    and the second one is drawn above the top of the drawing. It was.

    Every *running* total counts and not only the last, because a stack whose
    later members are negative passes through a height taller than where it ends.
    """
    running: dict[tuple[str, float], float] = {}
    heights: list[float] = []
    for item in series:
        for x, y in item.data:
            if not item.stack:
                heights.append(y)
                continue
            total = running.get((item.stack, x), 0.0) + y
            running[(item.stack, x)] = total
            heights.append(total)
    return heights


#: A range this small beside its own ends is flat: a float has no values between them
#: to step through, so ticks along it would never reach the far end.
FLAT: Final = 1e-12


def _scale_for(
    axis: Axis, values: list[float], *, include_zero: bool = False, headroom: bool = False
) -> Scale:
    """The data range for one axis, honouring any bounds the author set.

    An author may pin `min` or `max` — that is a statement about the subject, not
    about the drawing, which is why it is one of the few numbers they may write.

    `include_zero` stretches the range to the baseline. A bar says "this much of
    it" by its length, and a bar chart whose axis starts at 6.8 makes a value of
    7.0 look like nothing and 7.4 like three times nothing. A line makes no such
    claim, so it does not pay for this.
    """
    values = list(values)
    if include_zero:
        values.append(0.0)
    low = axis.minimum if axis.minimum is not None else min(values)
    high = axis.maximum if axis.maximum is not None else max(values)
    if headroom and axis.maximum is None and high > low:
        # Only when the author has not said where the top is. Pinning `max` is a
        # statement about the subject, and widening it would be overruling them.
        high += (high - low) * HEADROOM
    if high < low:
        raise DrawspecError(f"axis {axis.label!r} has a max below its min")
    if high - low <= FLAT * max(abs(low), abs(high)):
        if high > low and axis.minimum is not None and axis.maximum is not None:
            raise DrawspecError(
                f"axis {axis.label!r} runs from {low!r} to {high!r}, too close together to put "
                f"ticks between. Plot the difference from {low:g} instead."
            )
        # A flat series still has to be drawn somewhere: give it a unit of room, on the
        # side the author left open when they pinned the other.
        if (axis.minimum is None) == (axis.maximum is None):
            low, high = low - 0.5, high + 0.5
        elif axis.maximum is None:
            high = low + 1.0
        else:
            low = high - 1.0
    return Scale(low, high, 0.0, 1.0)


def _bar_room(axis: Axis, scale: Scale, series: tuple[Series, ...]) -> Scale:
    """Widen an unpinned horizontal range so the end bars stand inside the plot.

    A bar is centred on its x and is a band wide, so a range that stops exactly
    at the first and last x leaves half of each end bar outside the axes. Every
    bar chart with `categories` and no `min`/`max` did this: the categories sit
    at 1 … N and the range was 1 … N. Half a band on each side the author left
    open is the room those halves need; a side they pinned is theirs.
    """
    xs = sorted({x for item in series if item.mark == "bar" for x, _ in item.data})
    if len(xs) < 2:
        return scale
    half = min(second - first for first, second in pairwise(xs)) / 2
    low = scale.low if axis.minimum is not None else min(scale.low, xs[0] - half)
    high = scale.high if axis.maximum is not None else max(scale.high, xs[-1] + half)
    return Scale(low, high, scale.start, scale.end)


def _ticks(low: float, high: float) -> tuple[tuple[float, str], ...]:
    """Tick values and their labels, at a step a reader can do arithmetic with."""
    step = _nice_step((high - low) / TARGET_TICKS)
    first = math.ceil(low / step) * step
    values: list[float] = []
    value = first
    while value <= high + step * 1e-9:
        values.append(round(value, 10))
        value += step
    return tuple((item, _format_value(item, step)) for item in values)


def _named_ticks(axis: Axis) -> tuple[tuple[float, str], ...]:
    """One tick per category, at 1, 2, 3 …, or nothing for a numeric axis.

    A bar chart's horizontal axis is almost never a measurement — it is the
    quarters, the service models, the teams — and numbering them 0 to 4 asks the
    reader to hold a mapping the drawing never gave them. `min` and `max` still
    do the framing; this only replaces what the ticks say.
    """
    return tuple((float(index + 1), name) for index, name in enumerate(axis.categories))


def _nice_step(raw: float) -> float:
    if raw <= 0:
        return 1.0
    magnitude = float(10 ** math.floor(math.log10(raw)))
    for factor in NICE_STEPS:
        if raw <= factor * magnitude:
            return factor * magnitude
    return 10 * magnitude


def _format_value(value: float, step: float) -> str:
    """A tick label with as many decimals as the step needs, and no more."""
    decimals = max(0, -math.floor(math.log10(step))) if step < 1 else 0
    if abs(step * 10**decimals - round(step * 10**decimals)) > 1e-6:
        decimals += 1  # a step of 2.5 or 0.25: one place short reads 2.5 as "2"
    text = f"{value:.{decimals}f}"
    return "0" if text in ("-0", f"-0.{'0' * decimals}") else text


# ---------------------------------------------------------------------------
# Furniture
# ---------------------------------------------------------------------------


def _axes(left: float, right: float, top: float, bottom: float) -> tuple[Primitive, ...]:
    return (
        Path(AXIS_ROLE, points=((left, top), (left, bottom))),
        Path(AXIS_ROLE, points=((left, bottom), (right, bottom))),
    )


def _tick_marks(
    across_ticks: tuple[tuple[float, str], ...],
    up_ticks: tuple[tuple[float, str], ...],
    across: Scale,
    up: Scale,
    left: float,
    bottom: float,
    theme: Theme,
) -> tuple[Primitive, ...]:
    length = theme.edge.head_length
    marks: list[Primitive] = []
    for value, _ in across_ticks:
        x = across.to_pixels(value)
        marks.append(Path(AXIS_ROLE, points=((x, bottom), (x, bottom + length))))
    for value, _ in up_ticks:
        y = up.to_pixels(value)
        marks.append(Path(AXIS_ROLE, points=((left - length, y), (left, y))))
    return tuple(marks)


def _tick_labels(
    across_ticks: tuple[tuple[float, str], ...],
    across_labels: Sequence[TextBlock],
    up_ticks: tuple[tuple[float, str], ...],
    across: Scale,
    up: Scale,
    left: float,
    bottom: float,
    theme: Theme,
    measurer: TextMeasurer,
    gap: float,
) -> tuple[Primitive, ...]:
    size = theme.scale["label"]
    extents = measurer.measure("0", theme.font.default, size)
    labels: list[Primitive] = []
    top = bottom + theme.edge.head_length + gap
    for index, (value, text) in enumerate(across_ticks):
        block = across_labels[index] if index < len(across_labels) else None
        lines = [line.text for line in block] if block is not None else [text]
        for row, content in enumerate(lines):
            labels.append(
                TextRun(
                    FURNITURE_ROLE,
                    x=across.to_pixels(value),
                    y=top + extents.ascent + row * (block.advance if block else 0.0),
                    text=content,
                    level="label",
                    font=theme.font.default,
                    anchor="middle",
                )
            )
    for value, text in up_ticks:
        labels.append(
            TextRun(
                FURNITURE_ROLE,
                x=left - theme.edge.head_length - gap,
                y=up.to_pixels(value) + (extents.ascent - extents.descent) / 2,
                text=text,
                level="label",
                font=theme.font.default,
                anchor="end",
            )
        )
    return tuple(labels)


def _widest(
    ticks: tuple[tuple[float, str], ...], theme: Theme, measurer: TextMeasurer, size: float
) -> float:
    return max(
        (measurer.measure(text, theme.font.default, size).width for _, text in ticks),
        default=0.0,
    )


def _block_widest(blocks: Sequence[TextBlock]) -> float:
    return max((block.width for block in blocks), default=0.0)


def _band_labels(
    ticks: tuple[tuple[float, str], ...],
    axis: Axis,
    room: float,
    theme: Theme,
    measurer: TextMeasurer,
) -> tuple[TextBlock, ...]:
    """The horizontal axis's labels, each wrapped to the share of the axis it owns.

    A number is short and a category is a sentence — *Suspensió PROVISIONAL
    (mesura cautelar)* — and nothing used to stop one running into the next.
    Four of those at the default width overlapped by 27 units and the first
    began 55 units outside the canvas: text over text, and text off the sheet,
    which are the two failures the whole tool exists to make impossible.

    So a label gets the band its own tick owns, less a gap so two neighbours
    cannot touch, and is wrapped into it. A numeric axis is left alone: its
    labels are short by construction, and wrapping `1,000` would be worse than
    the problem.

    Raises:
        FitError: a single unbreakable word is wider than its band. Refusing is
            the promise being kept, not broken — the caller is told which label
            and how much room it had.
    """
    if not axis.categories or not ticks:
        return ()
    share = max(room / len(ticks) - theme.box.padding.horizontal, 1.0)
    blocks: list[TextBlock] = []
    for _, text in ticks:
        try:
            blocks.append(wrap(text, share, measurer, theme=theme, level="label"))
        except FitError as error:
            raise FitError(
                f"the category {text!r} does not fit the {share:.0f} units this axis gives "
                f"each of its {len(ticks)} labels, and it cannot be broken smaller. Shorten "
                f"it, give the chart more width, or use fewer categories."
            ) from error
    return tuple(blocks)


def _axis_labels(
    horizontal: Axis,
    vertical: Axis,
    left: float,
    right: float,
    top: float,
    bottom: float,
    floor: float,
    theme: Theme,
    measurer: TextMeasurer,
    gap: float,
) -> tuple[Primitive, ...]:
    """The two axis labels. The vertical one is rotated; the horizontal one is not.

    Decided once and constant in every chart, which is the whole of the rule — an
    author cannot choose, and neither can a diagram.

    Each is centred on the plot rather than on the canvas: an axis names the
    range it runs along, and the gutters at the two ends of that range are not
    the same size.
    """
    size = theme.scale["label"]
    extents = measurer.measure("0", theme.font.default, size)
    return (
        TextRun(
            FURNITURE_ROLE,
            x=(left + right) / 2,
            y=floor - gap - extents.descent,
            text=_with_unit(horizontal),
            level="label",
            font=theme.font.default,
            anchor="middle",
        ),
        TextRun(
            FURNITURE_ROLE,
            x=extents.ascent,
            y=(top + bottom) / 2,
            text=_with_unit(vertical),
            level="label",
            font=theme.font.default,
            anchor="middle",
            rotate=-90.0,
        ),
    )


def _with_unit(axis: Axis) -> str:
    return f"{axis.label} ({axis.unit})" if axis.unit else axis.label


def _caption_band(line: Extents, gap: float) -> float:
    """The bottom edge an axis caption needs: a gap, the caption, a gap.

    It is the gap *above* the caption that gets forgotten. `_axis_labels` sets
    the horizontal caption's baseline a descent up from the bottom edge, so a
    gutter of `line.height + gap` puts its cap-height exactly on the axis — the
    caption looks welded to the line it names.

    The rotated caption on the left hides the mistake, which is why it survived:
    a run rotated a quarter turn measures its own gap from the *descender* side,
    so `line.height + gap` there really is a gap. Nothing compared the two.
    """
    return gap + line.height + gap


# ---------------------------------------------------------------------------
# Series
# ---------------------------------------------------------------------------


def _series(
    series: Series, points: tuple[tuple[float, float], ...], theme: Theme, number: int
) -> tuple[Primitive, ...]:
    """The line, then a marker at every point — both from the same coordinates.

    Computing the marker's centre from the same tuple the path is built from is
    what makes "markers land on the line" structural rather than checked.
    """
    radius = theme.edge.head_length * MARKER_FRACTION
    whole = _series_item(number)
    line: list[Primitive] = [Path(series.role, points=points, item=whole)]
    line.extend(
        Ellipse(series.role, cx=x, cy=y, rx=radius, ry=radius, item=_point_item(number, at))
        for at, (x, y) in enumerate(points)
    )
    return tuple(line)


def _series_item(number: int) -> Item:
    """A series, by its index in `series`."""
    return Item.entry("series", number)


def _point_item(number: int, at: int) -> Item:
    """One value of a series, `point:<series>.<index>`, lit with its series."""
    return Item.entry("point", f"{number}.{at}", (_series_item(number).key,), named=False)


def _filled_marks(
    series: tuple[Series, ...],
    paths: list[tuple[tuple[float, float], ...]],
    across: Scale,
    baseline: float,
    plot_left: float,
    plot_right: float,
    theme: Theme,
) -> Marked:
    """Bars and areas — every mark that reaches the baseline.

    The fill comes from the theme's declared sequence rather than from the role,
    and is assigned by position among the filled marks. That is deliberate: three
    series of bars are three of the same *kind* of thing, so telling them apart
    is a job for a sequence the theme owns, not for inventing three roles.

    Where each bar landed comes back with the drawing rather than being worked
    out a second time by whatever wants to write a number on it: the number and
    the bar have to agree about where the bar is, and the cheapest way to
    guarantee that is for there to be one answer.
    """
    filled = [
        (item, points)
        for item, points in zip(series, paths, strict=True)
        if item.mark in ("bar", "area")
    ]
    if not filled:
        return Marked((), ())

    fills = {id(item): theme.mark.fill_for(index) for index, (item, _) in enumerate(filled)}
    inks = {id(item): theme.mark.colour_for(index) for index, (item, _) in enumerate(filled)}
    number_of = {id(item): index for index, item in enumerate(series)}
    primitives: list[Primitive] = []

    # Where each stack of areas has reached, per x. Separate from the bars' own
    # ledger below: a stack name means "pile these on each other", and piling an
    # area on a bar is not a drawing anyone wants.
    reached: dict[tuple[str, float], float] = {}
    for item, points in filled:
        if item.mark != "area":
            continue
        under = tuple(
            (x, reached.get((item.stack, x), baseline) if item.stack else baseline)
            for x, _ in points
        )
        crest = tuple(
            (x, ground - (baseline - y)) for (x, y), (_, ground) in zip(points, under, strict=True)
        )
        if item.stack:
            reached.update({(item.stack, x): y for x, y in crest})
        # Two primitives, because an area is two different claims. The region is
        # ground: it says "this much of the whole", and the verticals closing it
        # at either end are only where the drawing stops. Outlined, they read as
        # a measurement — over a bar chart they put a full-weight line straight
        # down through the bar at each end of the range. The line along the top
        # is the data, and it is drawn as a line, exactly like a `line` series.
        primitives.append(
            Polygon(
                item.role,
                points=(*crest, *reversed(under)),
                fill=fills[id(item)],
                fill_colour=inks[id(item)],
                region=True,
                item=_series_item(number_of[id(item)]),
            )
        )
        primitives.append(Path(item.role, points=crest, item=_series_item(number_of[id(item)])))

    bars = [(item, points) for item, points in filled if item.mark == "bar"]
    if not bars:
        return Marked(tuple(primitives), ())

    band = _band(across, [x for _, points in bars for x, _ in points], plot_left, plot_right)
    columns = _columns([item for item, _ in bars])
    usable = band * (1.0 - theme.mark.gap)
    width = usable / max(len(columns), 1)

    placed: list[Bar] = []
    tops: dict[tuple[str, float], float] = {}
    for item, points in bars:
        column = columns.index(item.stack or item.name)
        offset = -usable / 2 + column * width
        for at, ((x, y), (_, value)) in enumerate(zip(points, item.data, strict=True)):
            if item.stack:
                # A stack grows from wherever the pile has reached, not from the
                # baseline — which is the whole difference between stacked and
                # merely overlapping.
                floor = tops.get((item.stack, x), baseline)
                tops[(item.stack, x)] = floor - (baseline - y)
                low, high = sorted((floor, floor - (baseline - y)))
            else:
                floor = baseline
                low, high = sorted((baseline, y))
            left, right = x + offset, x + offset + width
            # A polygon rather than a rect, because a rect takes the theme's
            # corner radius and a bar with rounded corners no longer meets its
            # own baseline. The corner treatment belongs to boxes, which is
            # what the radius was chosen for.
            primitives.append(
                Polygon(
                    item.role,
                    points=((left, low), (right, low), (right, high), (left, high)),
                    fill=fills[id(item)],
                    fill_colour=inks[id(item)],
                    item=_point_item(number_of[id(item)], at),
                    grows_from=((left, floor), (right, floor)),
                )
            )
            # `low` and `high` are sorted by y, and y grows downwards — so `low`
            # is the edge away from the baseline and `high` is the one on it.
            placed.append(Bar(item, value, (left, low, right, high), stacked=bool(item.stack)))
    return Marked(tuple(primitives), tuple(placed))


def _bar_labels(
    bars: tuple[Bar, ...],
    theme: Theme,
    measurer: TextMeasurer,
    plot_top: float,
    decimals: int,
) -> tuple[Primitive, ...]:
    """The number each bar stands for, written on the bar. All of them or none.

    Where it goes follows from what is above the bar. A bar standing on its own
    has open sky over its top edge, and that is where a person writing on a
    printout puts the number. A segment of a stack does not — the next segment
    starts exactly there — so its number goes *inside* it, which is also what a
    person does, and it only gets one if the segment is tall enough to hold it.

    All or nothing per series, the same rule the point labels follow: numbering
    the bars that happen to have room reads as arbitrary, and it is not obvious
    from the drawing which rule was applied.
    """
    labels: list[Primitive] = []
    size = theme.scale["label"]
    gap = theme.edge.clearance
    for bar in bars:
        left, top, right, bottom = bar.box
        text = _printed(bar.value, decimals)
        extents = measurer.measure(text, theme.font.default, size)
        if extents.width > right - left:
            return ()  # the number is wider than the bar it belongs to
        above = top - gap - extents.descent
        inside = top + gap + extents.ascent
        if not bar.stacked and above - extents.ascent >= plot_top:
            baseline = above
        elif inside <= bottom - gap:
            baseline = inside
        else:
            return ()  # nowhere on this bar the number fits
        labels.append(
            TextRun(
                bar.series.role,
                x=(left + right) / 2,
                y=baseline,
                text=text,
                level="label",
                font=theme.font.default,
                anchor="middle",
            )
        )
    return tuple(labels)


def _printed(value: float, decimals: int) -> str:
    text = f"{value:.{decimals}f}"
    return text[1:] if text in ("-0", f"-0.{'0' * decimals}") else text


def _outline(primitive: Primitive) -> tuple[tuple[float, float], ...]:
    """A filled mark as the point-label search understands it: a path.

    A region is closed back to its first point; an area's top edge arrives here
    as an open `Path` and stays open. Both are things a label must not sit on.
    """
    if isinstance(primitive, Polygon):
        return (*primitive.points, primitive.points[0])
    if isinstance(primitive, Path):
        return primitive.points
    return ()


def _columns(bars: list[Series]) -> list[str]:
    """The side-by-side slots a band is divided into.

    One per stack, plus one per unstacked series — so two series in a stack share
    a slot and two that are not each get their own, which is what stacking means
    geometrically.
    """
    columns: list[str] = []
    for item in bars:
        key = item.stack or item.name
        if key not in columns:
            columns.append(key)
    return columns


def _band(across: Scale, values: list[float], plot_left: float, plot_right: float) -> float:
    """How much horizontal room one category has.

    The closest two distinct x values, which is the only spacing that cannot
    overlap whatever the data does. With a single category the whole plot is the
    band, halved so one bar does not span the axis end to end.
    """
    distinct = sorted(set(values))
    if len(distinct) < 2:
        return (plot_right - plot_left) / 2
    return min(second - first for first, second in pairwise(distinct))


def _point_decimals(series: tuple[Series, ...]) -> int:
    """The decimals the author wrote, the most any of these values carries.

    A point or bar label says *which* value this is, so it prints the value as
    written: `8.4` prints `8.4`, never `8`. It used to be the fewest decimals that
    kept the chart's values apart, which is right for 7.2 against 6.8 and wrong
    for 8.4 beside 12: no other value was near it, so it lost its decimal and the
    label claimed a number the data does not hold. Rounding the axis step was the
    rule before that, and failed the other way (four points near 7 all read `7`).

    Uniform across the drawing: every label in the set takes the most decimals
    any one value was written with, so `12.0` sits beside `8.4` and a column of
    numbers lines up the way a table's does. Capped, because past three the label
    is longer than the gap it has to sit in.
    """
    written = (_written_decimals(value) for item in series for _, value in item.data)
    return min(max(written, default=0), MAXIMUM_DECIMALS)


def _written_decimals(value: float) -> int:
    """How many decimals `value` was written with: `8.4` one, `12` and `12.0` none.

    Read from the shortest text that round-trips the float, which is what the
    JSON said, less any trailing zeros JSON could not have kept anyway.
    """
    exponent = Decimal(repr(float(value))).normalize().as_tuple().exponent
    return max(0, -exponent) if isinstance(exponent, int) else 0


def _point_labels(
    series: Series,
    points: tuple[tuple[float, float], ...],
    every_path: list[tuple[tuple[float, float], ...]],
    theme: Theme,
    measurer: TextMeasurer,
    left: float,
    right: float,
    top: float,
    bottom: float,
    decimals: int,
    taken: list[tuple[float, float, float, float]] | None = None,
) -> tuple[Primitive, ...]:
    """Labels for every point in a series, or none of them.

    `taken` holds the boxes of value labels already placed (bars, earlier
    series); a label never lands on one, and this series' own labels are
    appended to it once the series is placed.

    Above first, then below, then beside — and each of the two vertical positions
    in three alignments, because a point sitting *on* an axis has a centred label
    half outside the plot. Aligning it to start or end at the point keeps it
    inside without moving it off its own point, which is what a person would do
    by hand. The order is fixed, so the choice is the same on every run.

    All or nothing per series: see the module docstring for why.
    """
    size = theme.scale["label"]
    gap = theme.box.padding.top
    labels: list[Primitive] = []
    placed: list[tuple[float, float, float, float]] = []

    for (x, y), (_, value) in zip(points, series.data, strict=True):
        text = f"{value:.{decimals}f}"
        if text in ("-0", f"-0.{'0' * decimals}"):
            text = text[1:]
        extents = measurer.measure(text, theme.font.default, size)
        half = extents.width / 2

        above = y - gap - extents.descent
        below = y + gap + extents.ascent
        beside = y + (extents.ascent - extents.descent) / 2
        for anchor_x, anchor_y, anchor in (
            (x, above, "middle"),
            (x + gap, above, "start"),
            (x - gap, above, "end"),
            (x, below, "middle"),
            (x + gap, below, "start"),
            (x - gap, below, "end"),
            (x + gap, beside, "start"),
            (x - gap, beside, "end"),
        ):
            box = _label_box(anchor_x, anchor_y, anchor, extents.width, extents.height, half)
            if not _inside(box, left, right, top, bottom):
                continue
            if any(_crosses(box, path) for path in every_path):
                continue
            if any(_overlap(box, other) for other in [*(taken or ()), *placed]):
                continue
            placed.append(box)
            labels.append(
                TextRun(
                    series.role,
                    x=anchor_x,
                    y=anchor_y,
                    text=text,
                    level="label",
                    font=theme.font.default,
                    anchor=anchor,
                )
            )
            break
        else:
            # One point with nowhere clean to go costs the series its labels.
            return ()
    if taken is not None:
        taken.extend(placed)
    return tuple(labels)


def _overlap(
    first: tuple[float, float, float, float], second: tuple[float, float, float, float]
) -> bool:
    """Whether two label boxes come within `LABEL_DAYLIGHT` of each other."""
    a = _grown(first, LABEL_DAYLIGHT / 2)
    b = _grown(second, LABEL_DAYLIGHT / 2)
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _label_box(
    x: float, y: float, anchor: str, width: float, height: float, half: float
) -> tuple[float, float, float, float]:
    """`(left, top, right, bottom)` of a label drawn at `(x, y)` with `anchor`."""
    starts = {"middle": x - half, "start": x, "end": x - width}
    left = starts[anchor]
    return left, y - height, left + width, y


def _inside(
    box: tuple[float, float, float, float], left: float, right: float, top: float, bottom: float
) -> bool:
    return box[0] >= left and box[2] <= right and box[1] >= top and box[3] <= bottom


def _grown(box: tuple[float, float, float, float], by: float) -> tuple[float, float, float, float]:
    """`box` with `by` of margin on every side.

    Used for what a label must not *touch*, never for whether it is inside the
    plot: a label flush against the plot edge is fine — the edge is a boundary,
    not another mark — while a label flush against a line reads as sitting on it.
    """
    return box[0] - by, box[1] - by, box[2] + by, box[3] + by


def _crosses(box: tuple[float, float, float, float], path: tuple[tuple[float, float], ...]) -> bool:
    """Whether a label box comes within `LABEL_DAYLIGHT` of any segment of a path.

    Not-overlapping is too weak a test. A word whose descender stops a hair short
    of a dashed midline is not overlapping it and still reads as touching it —
    "Split the difference" ended exactly on the divider it was naming, because
    the box ended exactly there and the arithmetic said clear.
    """
    grown = _grown(box, LABEL_DAYLIGHT)
    return any(_segment_meets_box(first, second, grown) for first, second in pairwise(path))


def _segment_meets_box(
    first: tuple[float, float],
    second: tuple[float, float],
    box: tuple[float, float, float, float],
) -> bool:
    """Sampled rather than solved: a segment is checked at intervals along it.

    Cheaper than a line-rectangle intersection and much harder to get subtly
    wrong. The step count comes from the segment's own length rather than being
    fixed, because a fixed count is only fine while the segments are short: a
    quadrant's midline runs the height of the plot, and twenty-four samples along
    it step clean over a label a few units tall. That is a crossing reported as
    clear, which is the one direction this must not fail in.
    """
    left, top, right, bottom = box
    length = math.hypot(second[0] - first[0], second[1] - first[1])
    steps = max(24, int(length / 2))
    for index in range(steps + 1):
        fraction = index / steps
        x = first[0] + (second[0] - first[0]) * fraction
        y = first[1] + (second[1] - first[1]) * fraction
        if left <= x <= right and top <= y <= bottom:
            return True
    return False


__all__ = [
    "AXIS_ROLE",
    "CHART_ASPECT",
    "FURNITURE_ROLE",
    "MARKER_FRACTION",
    "MAXIMUM_DECIMALS",
    "TARGET_TICKS",
    "Scale",
    "chart_scene",
]


# ---------------------------------------------------------------------------
# quadrant
# ---------------------------------------------------------------------------


def _quadrant(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Two named directions, and things placed between them.

    A chart plots a series against a scale; a quadrant places named things in the
    plane and the *directions* are what carry the meaning — more of this, less of
    that. So there are no ticks and no numbers: a tick would invite a reader to
    read a value off a diagram whose author was making a comparison, not a
    measurement. What is drawn instead is the pair of midlines, because "which
    quarter is it in" is the question these diagrams are for.

    The axis furniture is the chart's, unchanged, which is the reason this lives
    here rather than in a family of its own.
    """
    positions = document.positions
    if not positions:
        raise DrawspecError("a quadrant needs at least one position")
    horizontal, vertical = document.axes

    width = document.width if document.width else theme.canvas.width
    height = document.height if document.height else width * QUADRANT_ASPECT

    size = theme.scale["label"]
    gap = theme.box.padding.top
    line = measurer.measure("0", theme.font.default, size)

    across = _quadrant_scale(horizontal, [item.across for item in positions])
    up = _quadrant_scale(vertical, [item.up for item in positions])

    # An axis's two end words take a row of their own between the axis and its
    # caption: under the horizontal axis, and — turned like the caption — beside
    # the vertical one.
    left = line.height + gap + (line.height + gap if vertical.ends else 0.0)
    bottom = _caption_band(line, gap) + (line.height + gap if horizontal.ends else 0.0)
    top = line.height + gap
    right = line.height + gap
    plot_left, plot_right = left, width - right
    plot_top, plot_bottom = top, height - bottom
    if plot_right - plot_left <= 0 or plot_bottom - plot_top <= 0:
        raise FitError(
            f"a quadrant {width:.0f} x {height:.0f} has no room for its plot once the "
            f"axis labels are measured. Give it more width or height."
        )
    _refuse_crowded_ends(horizontal, plot_right - plot_left, theme, measurer)
    _refuse_crowded_ends(vertical, plot_bottom - plot_top, theme, measurer)

    across = Scale(across.low, across.high, plot_left, plot_right)
    up = Scale(up.low, up.high, plot_bottom, plot_top)
    middle_x = (plot_left + plot_right) / 2
    middle_y = (plot_top + plot_bottom) / 2

    primitives: list[Primitive] = [
        *_axes(plot_left, plot_right, plot_top, plot_bottom),
        Path(DIVIDER_ROLE, points=((plot_left, middle_y), (plot_right, middle_y))),
        Path(DIVIDER_ROLE, points=((middle_x, plot_top), (middle_x, plot_bottom))),
        *_axis_labels(
            horizontal,
            vertical,
            plot_left,
            plot_right,
            plot_top,
            plot_bottom,
            height,
            theme,
            measurer,
            gap,
        ),
    ]

    primitives.extend(
        _axis_ends(
            horizontal, vertical, plot_left, plot_right, plot_top, plot_bottom, theme, measurer
        )
    )

    dividers: list[tuple[tuple[float, float], ...]] = [
        ((plot_left, middle_y), (plot_right, middle_y)),
        ((middle_x, plot_top), (middle_x, plot_bottom)),
    ]
    radius = theme.edge.head_length * MARKER_FRACTION
    names = _quadrant_names(
        document.quadrants,
        (plot_left, plot_top, plot_right, plot_bottom),
        theme,
        measurer,
    )
    placed: list[tuple[float, float, float, float]] = [box for box, _ in names]
    primitives.extend(run for _, run in names)
    number_of = {id(entry): index for index, entry in enumerate(document.positions)}
    for item in positions:
        point = Item.entry("position", number_of[id(item)])
        x, y = across.to_pixels(item.across), up.to_pixels(item.up)
        dot = (x - radius, y - radius, x + radius, y + radius)
        for box, run in names:
            if _overlaps(_grown(box, LABEL_DAYLIGHT), dot):
                raise FitError(
                    f"the point {item.text[:32]!r} lands on the quarter name "
                    f"{run.text!r}, written in that quarter's outer corner. Leave the "
                    f"corner its room — widen the axis's `min`/`max` — or shorten the name."
                )
        primitives.append(Ellipse(item.role, cx=x, cy=y, rx=radius, ry=radius, item=point))
        label = _place_label(
            item,
            x,
            y,
            placed,
            dividers,
            theme,
            measurer,
            plot_left,
            plot_right,
            plot_top,
            plot_bottom,
        )
        if label is None:
            raise FitError(
                f"the label {item.text[:32]!r} has nowhere to sit that is inside the "
                f"plot and clear of the other labels. Move it, shorten it, or give "
                f"the diagram more room."
            )
        box, primitive = label
        placed.append(box)
        primitives.append(replace(primitive, item=point))

    return Scene(
        width=width,
        height=height,
        primitives=tuple(primitives),
        title=document.title,
        description=document.description,
    )


#: How much of the ink a quadrant's quarter names take. They name the ground the
#: points stand on, so they sit behind them: legible, and plainly not a label.
QUARTER_NAME_OPACITY: Final = 0.55


def _quadrant_names(
    names: Sequence[str],
    plot: tuple[float, float, float, float],
    theme: Theme,
    measurer: TextMeasurer,
) -> list[tuple[tuple[float, float, float, float], TextRun]]:
    """Each quarter's name, faint, in the quarter's outer corner.

    Top right first and counter-clockwise, as Mermaid numbers them: so the
    first name is anchored to the plot's top-right corner, the second to its
    top-left, the third bottom-left, the fourth bottom-right. The outer corner
    is the one furthest from the midlines, where the points are least likely
    to be — and it keeps each name flush with an edge a reader's eye is already on.

    A name wider than half its quarter would reach across the midline into the
    next one, which is refused rather than wrapped: these are two or three words.
    """
    left, top, right, bottom = plot
    gap = theme.box.padding.top
    size = theme.scale["body"]
    extents = measurer.measure("0", theme.font.default, size)
    room = (right - left) / 2 - 2 * gap
    corners = (
        (right - gap, top + gap + extents.ascent, "end"),
        (left + gap, top + gap + extents.ascent, "start"),
        (left + gap, bottom - gap - extents.descent, "start"),
        (right - gap, bottom - gap - extents.descent, "end"),
    )
    placed: list[tuple[tuple[float, float, float, float], TextRun]] = []
    for name, (x, y, anchor) in zip(names, corners, strict=False):
        if not name:
            continue
        measured = measurer.measure(name, theme.font.default, size)
        if measured.width > room:
            raise FitError(
                f"the quarter name {name!r} is wider than half the plot, so it would "
                f"run into the next quarter. Shorten it, or give the diagram more width."
            )
        start = x if anchor == "start" else x - measured.width
        box = (start, y - extents.ascent, start + measured.width, y + extents.descent)
        placed.append(
            (
                box,
                TextRun(
                    FURNITURE_ROLE,
                    x=x,
                    y=y,
                    text=name,
                    level="body",
                    font=theme.font.default,
                    anchor=anchor,
                    opacity=QUARTER_NAME_OPACITY,
                ),
            )
        )
    return placed


def _axis_ends(
    horizontal: Axis,
    vertical: Axis,
    left: float,
    right: float,
    top: float,
    bottom: float,
    theme: Theme,
    measurer: TextMeasurer,
) -> tuple[Primitive, ...]:
    """The two end words of each axis, at its two ends.

    Under the horizontal axis the low word starts at the left end and the high
    one finishes at the right. Beside the vertical axis they are turned like its
    caption, reading upwards: the low word starting at the bottom, the high one
    finishing at the top. Both sit in the row the gutters reserved for them,
    between the axis and its caption.
    """
    size = theme.scale["label"]
    gap = theme.box.padding.top
    line = measurer.measure("0", theme.font.default, size)
    runs: list[Primitive] = []
    if len(horizontal.ends) == 2:
        y = bottom + gap + line.ascent
        for text, x, anchor in (
            (horizontal.ends[0], left, "start"),
            (horizontal.ends[1], right, "end"),
        ):
            runs.append(
                TextRun(
                    FURNITURE_ROLE,
                    x=x,
                    y=y,
                    text=text,
                    level="label",
                    font=theme.font.default,
                    anchor=anchor,
                )
            )
    if len(vertical.ends) == 2:
        x = left - gap - line.descent
        for text, y, anchor in (
            (vertical.ends[0], bottom, "start"),
            (vertical.ends[1], top, "end"),
        ):
            runs.append(
                TextRun(
                    FURNITURE_ROLE,
                    x=x,
                    y=y,
                    text=text,
                    level="label",
                    font=theme.font.default,
                    anchor=anchor,
                    rotate=-90.0,
                )
            )
    return tuple(runs)


def _refuse_crowded_ends(axis: Axis, length: float, theme: Theme, measurer: TextMeasurer) -> None:
    """Two end words that would meet in the middle of their axis are refused."""
    if len(axis.ends) != 2:
        return
    size = theme.scale["label"]
    total = sum(measurer.measure(text, theme.font.default, size).width for text in axis.ends)
    if total + theme.box.padding.top * 2 > length:
        raise FitError(
            f"the ends {list(axis.ends)!r} of the axis {axis.label!r} are wider together "
            f"than the axis is long. Shorten them, or give the diagram more room."
        )


def _quadrant_scale(axis: Axis, values: list[float]) -> Scale:
    """The range one direction runs over, padded so a point on the end is visible."""
    low = axis.minimum if axis.minimum is not None else min([*values, 0.0])
    high = axis.maximum if axis.maximum is not None else max([*values, 1.0])
    if high <= low:
        low, high = low - 0.5, low + 0.5
    margin = (high - low) * QUADRANT_MARGIN
    return Scale(low - margin, high + margin, 0.0, 1.0)


def _scatter(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Two continuous axes, and points placed by what they measure.

    Nearest `quadrant` in shape — two named axes, each item one labelled point —
    and nearest `chart` in what it draws: real ticks. A scatter's whole point is
    reading approximate values off it, which is exactly what `quadrant` refuses
    to invite, so it reuses chart's ticked-axis furniture for both axes (neither
    is categorical here, so the horizontal one needs none of chart's label
    wrapping — `_tick_labels` falls back to a tick's own short text whenever it
    is handed no wrapped blocks) and `quadrant`'s label placement with no
    dividers to dodge, only the other labels.
    """
    positions = document.positions
    if not positions:
        raise DrawspecError("a scatter needs at least one position")
    horizontal, vertical = document.axes

    width = document.width if document.width else theme.canvas.width
    height = document.height if document.height else width * QUADRANT_ASPECT

    label_size = theme.scale["label"]
    gap = theme.box.padding.top
    tick = theme.edge.head_length
    line = measurer.measure("0", theme.font.default, label_size)

    across = _scale_for(horizontal, [item.across for item in positions], headroom=True)
    up = _scale_for(vertical, [item.up for item in positions], headroom=True)
    across_ticks = _ticks(across.low, across.high)
    up_ticks = _ticks(up.low, up.high)

    widest = _widest(up_ticks, theme, measurer, label_size)
    left = line.height + gap + widest + gap + tick
    top = line.height + gap
    right = max(_widest(across_ticks, theme, measurer, label_size) / 2, line.height) + gap
    bottom = tick + gap + line.height + _caption_band(line, gap)

    plot_left, plot_right = left, width - right
    plot_top, plot_bottom = top, height - bottom
    if plot_right - plot_left <= 0 or plot_bottom - plot_top <= 0:
        raise FitError(
            f"a scatter {width:.0f} x {height:.0f} has no room left for the plot once its "
            f"axis labels and ticks are measured. Give the diagram more width or height."
        )

    across = Scale(across.low, across.high, plot_left, plot_right)
    up = Scale(up.low, up.high, plot_bottom, plot_top)

    primitives: list[Primitive] = [
        *_axes(plot_left, plot_right, plot_top, plot_bottom),
        *_tick_marks(across_ticks, up_ticks, across, up, plot_left, plot_bottom, theme),
        *_tick_labels(
            across_ticks, (), up_ticks, across, up, plot_left, plot_bottom, theme, measurer, gap
        ),
        *_axis_labels(
            horizontal,
            vertical,
            plot_left,
            plot_right,
            plot_top,
            plot_bottom,
            height,
            theme,
            measurer,
            gap,
        ),
    ]

    radius = theme.edge.head_length * MARKER_FRACTION
    placed: list[tuple[float, float, float, float]] = []
    number_of = {id(entry): index for index, entry in enumerate(document.positions)}
    for item in positions:
        point = Item.entry("position", number_of[id(item)])
        x, y = across.to_pixels(item.across), up.to_pixels(item.up)
        primitives.append(Ellipse(item.role, cx=x, cy=y, rx=radius, ry=radius, item=point))
        label = _place_label(
            item, x, y, placed, (), theme, measurer, plot_left, plot_right, plot_top, plot_bottom
        )
        if label is None:
            raise FitError(
                f"the label {item.text[:32]!r} has nowhere to sit that is inside the "
                f"plot and clear of the other labels. Move it, shorten it, or give "
                f"the diagram more room."
            )
        box, primitive = label
        placed.append(box)
        primitives.append(replace(primitive, item=point))

    return Scene(
        width=width,
        height=height,
        primitives=tuple(primitives),
        title=document.title,
        description=document.description,
    )


def _place_label(
    item: Position,
    x: float,
    y: float,
    placed: list[tuple[float, float, float, float]],
    dividers: Sequence[tuple[tuple[float, float], ...]],
    theme: Theme,
    measurer: TextMeasurer,
    left: float,
    right: float,
    top: float,
    bottom: float,
) -> tuple[tuple[float, float, float, float], Primitive] | None:
    """A label beside its own point, inside the plot and clear of everything else.

    The same eight positions the chart's point labels use, and the same fixed
    order, so the choice is the same on every run. What differs is what it dodges:
    a quadrant has no curve, and what it does have is the two midlines and the
    labels already placed.

    A point sitting *on* both midlines — dead centre is a real answer in these
    diagrams — is what makes the four diagonals necessary. Above, below, left and
    right all straddle one divider or the other there, and a corner position that
    is only offset vertically has its edge flush against the vertical divider. It
    used to pass by touching it exactly.
    """
    gap = theme.box.padding.top
    extents = measurer.measure(item.text, theme.font.default, theme.scale["label"])
    half = extents.width / 2
    above = y - gap - extents.descent
    below = y + gap + extents.ascent
    beside = y + (extents.ascent - extents.descent) / 2
    for anchor_x, anchor_y, anchor in (
        (x, above, "middle"),
        (x, below, "middle"),
        (x + gap, beside, "start"),
        (x - gap, beside, "end"),
        (x + gap, above, "start"),
        (x - gap, above, "end"),
        (x + gap, below, "start"),
        (x - gap, below, "end"),
    ):
        box = _label_box(anchor_x, anchor_y, anchor, extents.width, extents.height, half)
        if not _inside(box, left, right, top, bottom):
            continue
        if any(_overlaps(box, other) for other in placed):
            continue
        if any(_crosses(box, divider) for divider in dividers):
            continue
        return box, TextRun(
            item.role,
            x=anchor_x,
            y=anchor_y,
            text=item.text,
            level="label",
            font=theme.font.default,
            anchor=anchor,
        )
    return None


def _overlaps(
    first: tuple[float, float, float, float], second: tuple[float, float, float, float]
) -> bool:
    """Whether two labels are within `LABEL_DAYLIGHT` of each other.

    Same reasoning as `_crosses`: two words a hair apart read as one word.
    """
    grown = _grown(second, LABEL_DAYLIGHT)
    return (
        first[0] < grown[2] and grown[0] < first[2] and first[1] < grown[3] and grown[1] < first[3]
    )


# ---------------------------------------------------------------------------
# curve
# ---------------------------------------------------------------------------


def _curve(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Named shapes with labelled waypoints. A drawing, not a measurement.

    The hype cycle, the EVM S-curves, a sprint burn-down. These look like charts
    and are not: nobody has the numbers behind a hype cycle, and drawing ticks on
    one would invite a reader to read values off a shape somebody sketched. So
    the axes are labelled and bare, exactly as in `quadrant`, and the waypoints
    carry names rather than values.

    The curve itself is **sampled into a polyline** rather than emitted as a
    Bézier, which is how `cycle` already draws its arcs: the smoothing is
    drawspec's business, and a reader's renderer should be handed the shape
    rather than a recipe for it.

    **`categories` name marks along an axis, and are the one thing that goes on
    one.** *Bare* above means bare of *numbers*: a tick reading `0.6` on a shape
    nobody measured is the false precision this kind exists to avoid, and *dia 1*
    and *últim dia* are not that — they are two places on the axis, named, which
    is what the source sheets label. So a curve axis draws its categories and
    never draws computed ticks. The field used to be accepted here and silently
    do nothing, which the format page promises not to do: refused by name rather
    than ignored.
    """
    curves = document.curves
    if not curves:
        raise DrawspecError("a curve diagram needs at least one curve")
    horizontal, vertical = document.axes

    width = document.width if document.width else theme.canvas.width
    height = document.height if document.height else width * CHART_ASPECT

    size = theme.scale["label"]
    gap = theme.box.padding.top
    line = measurer.measure("0", theme.font.default, size)
    names = max(
        (measurer.measure(item.name, theme.font.default, size).width for item in curves),
        default=0.0,
    )

    every = [point for item in curves for point in item.waypoints]
    across = _quadrant_scale(horizontal, [point.across for point in every])
    up = _quadrant_scale(vertical, [point.up for point in every])

    # Named marks take room in the gutters they sit in, measured before the plot
    # is placed rather than drawn over it afterwards.
    tick = theme.edge.head_length
    across_names = _curve_marks(horizontal, [point.across for point in every])
    up_names = _curve_marks(vertical, [point.up for point in every])
    across_band = line.height + tick + gap if across_names else 0.0
    up_band = (
        max(
            (measurer.measure(text, theme.font.default, size).width for _, text in up_names),
            default=0.0,
        )
        + tick
        + gap
        if up_names
        else 0.0
    )

    plot_left = line.height + gap + up_band
    plot_top = line.height + gap
    plot_bottom = height - _caption_band(line, gap) - across_band
    # Room on the right for the name that sits at the end of each curve.
    plot_right = width - names - gap * 2
    if plot_right - plot_left <= 0 or plot_bottom - plot_top <= 0:
        raise FitError(
            f"a curve diagram {width:.0f} x {height:.0f} has no room for its plot once "
            f"the axis labels and the curve names are measured. Give it more width, or "
            f"shorten the names."
        )

    across = Scale(across.low, across.high, plot_left, plot_right)
    up = Scale(up.low, up.high, plot_bottom, plot_top)

    primitives: list[Primitive] = [
        *_axes(plot_left, plot_right, plot_top, plot_bottom),
        *_axis_labels(
            horizontal,
            vertical,
            plot_left,
            plot_right,
            plot_top,
            plot_bottom,
            height,
            theme,
            measurer,
            gap,
        ),
    ]

    drawn = [
        _smooth([(across.to_pixels(p.across), up.to_pixels(p.up)) for p in item.waypoints])
        for item in curves
    ]
    # The names go down first and their boxes are kept, so a waypoint label at
    # the end of a curve does not land on the curve's own name — the two would
    # be saying different things about the same point.
    placed: list[tuple[float, float, float, float]] = []
    curve_of = {
        id(curve): Item.entry("curve", index) for index, curve in enumerate(document.curves)
    }
    for item, path in zip(curves, drawn, strict=True):
        primitives.append(Path(item.role, points=path, item=curve_of[id(item)]))
        if not item.name:
            continue
        end_x, end_y = path[-1]
        extents = measurer.measure(item.name, theme.font.default, size)
        placed.append(
            _label_box(
                end_x + gap,
                end_y + (line.ascent - line.descent) / 2,
                "start",
                extents.width,
                extents.height,
                extents.width / 2,
            )
        )
        primitives.append(
            TextRun(
                item.role,
                x=end_x + gap,
                y=end_y + (line.ascent - line.descent) / 2,
                text=item.name,
                level="label",
                font=theme.font.default,
                anchor="start",
                item=curve_of[id(item)],
            )
        )

    radius = theme.edge.head_length * MARKER_FRACTION
    for item in curves:
        for point in item.waypoints:
            if not point.text:
                continue
            x, y = across.to_pixels(point.across), up.to_pixels(point.up)
            primitives.append(
                Ellipse(item.role, cx=x, cy=y, rx=radius, ry=radius, item=curve_of[id(item)])
            )
            label = _place_label(
                Position(text=point.text, across=point.across, up=point.up, role=item.role),
                x,
                y,
                placed,
                drawn,
                theme,
                measurer,
                plot_left,
                plot_right,
                plot_top,
                plot_bottom,
            )
            if label is None:
                raise FitError(
                    f"the waypoint {point.text[:32]!r} has nowhere to sit that is inside "
                    f"the plot and clear of the curves. Move it, shorten it, or give the "
                    f"diagram more room."
                )
            box, primitive = label
            placed.append(box)
            primitives.append(replace(primitive, item=curve_of[id(item)]))

    primitives.extend(_curve_spans(document, across, up, width, height, theme, measurer))
    primitives.extend(
        _curve_mark_primitives(
            across_names,
            up_names,
            across,
            up,
            plot_left,
            plot_bottom,
            tick,
            gap,
            width,
            height,
            theme,
            measurer,
        )
    )

    return Scene(
        width=width,
        height=height,
        primitives=tuple(primitives),
        title=document.title,
        description=document.description,
    )


def _curve_marks(axis: Axis, values: Sequence[float]) -> tuple[tuple[float, str], ...]:
    """`axis.categories` as (value, name) pairs spread along the range drawn.

    Spread over the range the *waypoints* occupy rather than over the plot's
    pixels, so the first and last name land exactly where the curve starts and
    ends. On the EVM and burn-down sheets those two points are the whole subject —
    *dia 1* is where the line leaves the corner — and a name sitting a margin's
    width away from it would be naming somewhere else.

    One category is placed at the midpoint: with nothing to span between, the
    middle is the only position that is not a claim about which end it means.
    """
    if not axis.categories:
        return ()
    low = min(values, default=0.0)
    high = max(values, default=1.0)
    count = len(axis.categories)
    if count == 1:
        return ((low + (high - low) / 2, axis.categories[0]),)
    return tuple(
        (low + (high - low) * index / (count - 1), name)
        for index, name in enumerate(axis.categories)
    )


def _curve_mark_primitives(
    across_names: tuple[tuple[float, str], ...],
    up_names: tuple[tuple[float, str], ...],
    across: Scale,
    up: Scale,
    left: float,
    bottom: float,
    tick: float,
    gap: float,
    width: float,
    height: float,
    theme: Theme,
    measurer: TextMeasurer,
) -> tuple[Primitive, ...]:
    """A tick and its name for each named mark, outside the plot.

    Each name is centred on the tick it belongs to, because a mark names one
    place on the axis and anything but centred is a claim about a different one.

    Raises:
        FitError: two neighbouring names would overlap, or one would run off the
            sheet. Those are the two failures a mark can have, and both are
            refused rather than drawn: they are text over text and text outside
            the canvas, which the clearance pass cannot help with because neither
            of them is a stroke. The message names the mark and the shortfall.
    """
    size = theme.scale["label"]
    line = measurer.measure("0", theme.font.default, size)
    primitives: list[Primitive] = []

    across_edges: list[tuple[float, float, str]] = []
    for value, text in across_names:
        x = across.to_pixels(value)
        extents = measurer.measure(text, theme.font.default, size)
        primitives.append(Path(AXIS_ROLE, points=((x, bottom), (x, bottom + tick))))
        primitives.append(
            TextRun(
                FURNITURE_ROLE,
                x=x,
                y=bottom + tick + gap + line.ascent,
                text=text,
                level="label",
                font=theme.font.default,
                anchor="middle",
            )
        )
        across_edges.append((x - extents.width / 2, x + extents.width / 2, text))

    up_edges: list[tuple[float, float, str]] = []
    for value, text in up_names:
        y = up.to_pixels(value)
        baseline = y + (line.ascent - line.descent) / 2
        primitives.append(Path(AXIS_ROLE, points=((left - tick, y), (left, y))))
        primitives.append(
            TextRun(
                FURNITURE_ROLE,
                x=left - tick - gap,
                y=baseline,
                text=text,
                level="label",
                font=theme.font.default,
                anchor="end",
            )
        )
        up_edges.append((baseline - line.ascent, baseline + line.descent, text))

    # Both axes, the same two checks. The vertical one is not a symmetry for its
    # own sake: `up` maps values to pixels *downwards*, so two categories a
    # reader would call adjacent are adjacent in the opposite order, and a pair
    # of names close together on a short axis stack on each other exactly as two
    # long names do side by side.
    _refuse_bad_marks(across_edges, width, "width", "shorten them")
    _refuse_bad_marks(up_edges, height, "height", "shorten them")
    return tuple(primitives)


def _refuse_bad_marks(
    edges: Sequence[tuple[float, float, str]], extent: float, axis: str, remedy: str
) -> None:
    """Refuse any mark that leaves the sheet, or any pair that overlaps.

    `edges` are `(near, far, name)` along the direction the marks are spread in —
    left-to-right for the horizontal axis, top-to-bottom for the vertical one.

    Raises:
        FitError: naming the mark and the shortfall in units.
    """
    for near, far, text in edges:
        over = max(-near, far - extent)
        if over > 0:
            raise FitError(
                f"the axis mark {text!r} needs {over:.0f} units past the edge of a "
                f"{extent:.0f}-unit {axis} to be centred on the place it names. Give the "
                f"diagram more {axis}, or shorten it."
            )
    for (_, far, first), (following, _, second) in pairwise(sorted(edges)):
        if following < far:
            raise FitError(
                f"the axis marks {first!r} and {second!r} overlap by "
                f"{far - following:.0f} units. Give the diagram more {axis}, {remedy}, "
                f"or name fewer places on the axis."
            )


def _curve_spans(
    document: Document,
    across: Scale,
    up: Scale,
    width: float,
    height: float,
    theme: Theme,
    measurer: TextMeasurer,
) -> list[Primitive]:
    """The named distances between two waypoints, capped at both ends.

    On the earned-value original the two quantities the drawing exists to
    explain are gaps: the cost variance is how far the earned value is below
    the actual cost, and the schedule variance is how far behind it is. Neither
    is a point, so neither could be said, and both were pushed into the caption
    as formulas — which states them and does not show them.

    The two are not the same shape either: one is vertical and one horizontal.
    That is why this measures between two **waypoints** rather than along an
    axis: two points at one moment give a vertical bar, two at one value give a
    horizontal one, and neither case is special.

    The label sits beside the middle of the bar, pushed off it by the theme's
    own clearance, preferring the right of a vertical bar and below a horizontal
    one. Preferring rather than deriving from the bar's own direction: two spans
    that meet at a shared waypoint — which is exactly what a cost variance and a
    schedule variance do — otherwise take normals that both point into the
    corner they share, and the two labels land on each other.

    **Preferring, not insisting.** A span against the right-hand edge of the
    plot has no room on its right, and a label written there is a label the
    canvas clips — the failure this whole family exists to prevent. So the other
    side is tried, and when neither fits the drawing is refused with the span
    named.

    Raises:
        FitError: a span's two waypoints are the same point, so there is no
            distance to draw; or its name fits on neither side of the bar.
    """
    if not document.spans:
        return []
    marked = {
        point.id: (across.to_pixels(point.across), up.to_pixels(point.up))
        for curve in document.curves
        for point in curve.waypoints
        if point.id
    }
    cap = theme.edge.head_length * MARKER_FRACTION * 2
    primitives: list[Primitive] = []
    for number, span in enumerate(document.spans):
        _at_primitives = len(primitives)
        start, finish = marked[span.start], marked[span.end]
        length = math.hypot(finish[0] - start[0], finish[1] - start[1])
        if length <= _TOLERANCE:
            # Two different waypoints at one place. The schema catches the pair
            # whose coordinates are written the same; this catches the pair that
            # *lands* the same once the scale has been applied. Refused either
            # way rather than dropped: a span that quietly vanishes is the one
            # outcome worse than a span that cannot be drawn, because the author
            # asked for exactly this gap to be visible.
            raise FitError(
                f"the span {span.text[:32]!r} runs between two waypoints that land on the "
                f"same point, so there is no distance to draw. Check that {span.start!r} "
                f"and {span.end!r} are where you meant them."
            )
        towards = ((finish[0] - start[0]) / length, (finish[1] - start[1]) / length)
        sideways = (-towards[1] * cap, towards[0] * cap)
        # Right for a vertical bar, down for a horizontal one.
        normal = (-towards[1], towards[0])
        if normal[0] < -_TOLERANCE or (abs(normal[0]) <= _TOLERANCE and normal[1] < 0):
            normal = (-normal[0], -normal[1])
        primitives.append(Path(AXIS_ROLE, points=(start, finish)))
        for end in (start, finish):
            primitives.append(
                Path(
                    AXIS_ROLE,
                    points=(
                        (end[0] - sideways[0] / 2, end[1] - sideways[1] / 2),
                        (end[0] + sideways[0] / 2, end[1] + sideways[1] / 2),
                    ),
                )
            )
        # Wrapped, like every other text field: `**bold**` and `` `code` `` are
        # the author's to write, and a newline makes a lead over its detail.
        block = wrap(span.text, width, measurer, theme=theme, level="label")
        away = theme.edge.clearance + (
            block.width / 2 if abs(normal[0]) > abs(normal[1]) else block.height / 2
        )
        middle = ((start[0] + finish[0]) / 2, (start[1] + finish[1]) / 2)
        for side in (normal, (-normal[0], -normal[1])):
            x = middle[0] + side[0] * away
            y = middle[1] + side[1] * away
            if (
                x - block.width / 2 >= 0
                and x + block.width / 2 <= width
                and y - block.height / 2 >= 0
                and y + block.height / 2 <= height
            ):
                break
        else:
            raise FitError(
                f"the span {span.text[:32]!r} has no room for its name on either side of "
                f"the {length:.0f} units it measures. Shorten it, or give the diagram "
                f"more width."
            )
        primitives.extend(centred_lines(block, x, y - block.height / 2, AXIS_ROLE, "label"))
        _item = Item.entry("span", number)
        tag_since(primitives, _at_primitives, _item)
    return primitives


def _smooth(points: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """A Catmull-Rom spline through every point, sampled into a polyline.

    Through, not near: a waypoint is a named place on the curve, and a spline
    that merely approached it would put the marker off the line — the one defect
    this family already forbids. Two points stay a straight line, which is what
    an "ideal" burn-down is and what smoothing it would spoil.
    """
    if len(points) < 3:
        return tuple(points)
    padded = [points[0], *points, points[-1]]
    sampled: list[tuple[float, float]] = [points[0]]
    for first, second, third, fourth in zip(
        padded, padded[1:], padded[2:], padded[3:], strict=False
    ):
        for step in range(1, CURVE_STEPS + 1):
            fraction = step / CURVE_STEPS
            squared = fraction * fraction
            cubed = squared * fraction
            sampled.append(
                (
                    0.5
                    * (
                        2 * second[0]
                        + (-first[0] + third[0]) * fraction
                        + (2 * first[0] - 5 * second[0] + 4 * third[0] - fourth[0]) * squared
                        + (-first[0] + 3 * second[0] - 3 * third[0] + fourth[0]) * cubed
                    ),
                    0.5
                    * (
                        2 * second[1]
                        + (-first[1] + third[1]) * fraction
                        + (2 * first[1] - 5 * second[1] + 4 * third[1] - fourth[1]) * squared
                        + (-first[1] + 3 * second[1] - 3 * third[1] + fourth[1]) * cubed
                    ),
                )
            )
    return tuple(sampled)


# ---------------------------------------------------------------------------
# chart, horizontal bars
# ---------------------------------------------------------------------------

#: The most of the canvas width the category names on the left may take. A
#: horizontal bar chart exists for names too long to sit under a column, so they
#: get a real share — but the bars are the point, and past this they wrap.
NAME_SHARE: Final = 0.36


def _across_bars(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """A bar chart lying on its side: `categories` on the vertical axis.

    Each point is `[amount, position]` — the amount along the horizontal axis,
    the position the category it belongs to, 1 for the first. The categories
    run down the page in the order written, because that is the order a reader
    reads a list in: an *ordered* bar chart puts its first entry at the top.

    The names sit to the left of the axis, right-aligned against it and wrapped
    to at most `NAME_SHARE` of the width — the long name is why anyone turns a
    bar chart on its side. Each bar grows right from zero, and its number, when
    `values` is on, is written past its end, in a gutter reserved for the
    widest one so that no number is ever dropped for want of room.

    The rest is the upright chart's furniture with the axes' jobs exchanged:
    numbered ticks along the bottom, the amount's label and unit under them, the
    category axis's label rotated at the far left, the key under everything.
    """
    horizontal, vertical = document.axes
    width = document.width if document.width else theme.canvas.width
    height = document.height if document.height else width * CHART_ASPECT

    size = theme.scale["label"]
    gap = theme.box.padding.top
    tick = theme.edge.head_length
    line = measurer.measure("0", theme.font.default, size)
    count = len(vertical.categories)

    # The same series with each point turned round to (position, amount), so the
    # piling arithmetic the upright chart uses runs unchanged.
    turned = tuple(
        Series(item.name, tuple((p, a) for a, p in item.data), item.role, item.mark, item.stack)
        for item in document.series
    )
    amounts = _scale_for(horizontal, _stacked_heights(turned), include_zero=True, headroom=True)
    ticks = _ticks(amounts.low, amounts.high)

    key = entries_for([(item.name, item.role, True) for item in document.series], theme)
    legend = height_of(key, theme, measurer, width)

    decimals = _point_decimals(turned)
    unstacked = [item for item in document.series if not item.stack]
    widest_value = max(
        (
            measurer.measure(_printed(a, decimals), theme.font.default, size).width
            for item in unstacked
            for a, _ in item.data
        ),
        default=0.0,
    )
    names = []
    for name in vertical.categories:
        try:
            names.append(wrap(name, width * NAME_SHARE, measurer, theme=theme, level="label"))
        except FitError as error:
            raise FitError(
                f"the category {name!r} has a word wider than the {width * NAME_SHARE:.0f} "
                f"units the names may take. Shorten it, or give the chart more width."
            ) from error

    left = line.height + gap + _block_widest(names) + gap + tick
    right = max(_widest(ticks, theme, measurer, size) / 2, line.height)
    if document.values and widest_value:
        right = max(right, gap + widest_value + line.height / 2)
    top = line.height
    bottom = tick + gap + line.height + _caption_band(line, gap) + legend

    plot_left, plot_right = left, width - right
    plot_top, plot_bottom = top, height - bottom
    if plot_right - plot_left <= 0 or plot_bottom - plot_top <= 0:
        raise FitError(
            f"a chart {width:.0f} x {height:.0f} has no room left for the bars once the "
            f"category names, ticks and axis labels are measured. Give it more width or "
            f"height, or shorten the names."
        )
    row = (plot_bottom - plot_top) / count
    for name, block in zip(vertical.categories, names, strict=True):
        if block.height > row:
            raise FitError(
                f"the category {name!r} wraps to {len(block)} lines, taller than the "
                f"{row:.0f} units each of the {count} rows has. Shorten it, give the chart "
                f"more height, or use fewer categories."
            )

    across = Scale(amounts.low, amounts.high, plot_left, plot_right)
    zero = across.to_pixels(min(max(0.0, amounts.low), amounts.high))

    def middle(position: float) -> float:
        return plot_top + (position - 0.5) * row

    fills = {id(item): theme.mark.fill_for(index) for index, item in enumerate(document.series)}
    inks = {id(item): theme.mark.colour_for(index) for index, item in enumerate(document.series)}
    columns = _columns(list(document.series))
    usable = row * (1.0 - theme.mark.gap)
    thickness = usable / max(len(columns), 1)

    bars: list[Primitive] = []
    numbers: list[tuple[Series, float, tuple[float, float, float, float]]] = []
    reached: dict[tuple[str, float], float] = {}
    for number, item in enumerate(document.series):
        slot = columns.index(item.stack or item.name)
        for at, (amount, position) in enumerate(item.data):
            upper = middle(position) - usable / 2 + slot * thickness
            lower = upper + thickness
            start = reached.get((item.stack, position), zero) if item.stack else zero
            end = start + across.to_pixels(amount) - zero
            if item.stack:
                reached[(item.stack, position)] = end
            low, high = sorted((start, end))
            bars.append(
                Polygon(
                    item.role,
                    points=((low, upper), (high, upper), (high, lower), (low, lower)),
                    fill=fills[id(item)],
                    fill_colour=inks[id(item)],
                    item=_point_item(number, at),
                    grows_from=((start, upper), (start, lower)),
                )
            )
            numbers.append((item, amount, (low, upper, high, lower)))

    primitives: list[Primitive] = [*bars, *_axes(plot_left, plot_right, plot_top, plot_bottom)]
    for value, _ in ticks:
        x = across.to_pixels(value)
        primitives.append(Path(AXIS_ROLE, points=((x, plot_bottom), (x, plot_bottom + tick))))
    for index in range(count):
        y = middle(index + 1)
        primitives.append(Path(AXIS_ROLE, points=((plot_left - tick, y), (plot_left, y))))

    baseline = plot_bottom + tick + gap + line.ascent
    for value, text in ticks:
        primitives.append(
            TextRun(
                FURNITURE_ROLE,
                x=across.to_pixels(value),
                y=baseline,
                text=text,
                level="label",
                font=theme.font.default,
                anchor="middle",
            )
        )
    names_right = plot_left - tick - gap
    for index, block in enumerate(names):
        top_of = middle(index + 1) - block.height / 2
        for number, entry in enumerate(block):
            primitives.append(
                TextRun(
                    FURNITURE_ROLE,
                    x=names_right,
                    y=top_of + block.baseline(number),
                    text=entry.text,
                    level="label",
                    font=theme.font.default,
                    anchor="end",
                )
            )
    primitives.extend(
        _axis_labels(
            horizontal,
            vertical,
            plot_left,
            plot_right,
            plot_top,
            plot_bottom,
            height - legend,
            theme,
            measurer,
            gap,
        )
    )
    primitives.extend(primitives_for(key, theme, measurer, left, height - legend, width - left))
    if document.values:
        primitives.extend(_across_bar_labels(numbers, theme, measurer, decimals))

    return Scene(
        width=width,
        height=height,
        primitives=tuple(primitives),
        title=document.title,
        description=document.description,
    )


def _across_bar_labels(
    numbers: list[tuple[Series, float, tuple[float, float, float, float]]],
    theme: Theme,
    measurer: TextMeasurer,
    decimals: int,
) -> tuple[Primitive, ...]:
    """Each bar's number: past its end when it stands alone, inside it when stacked.

    The upright chart's rule turned on its side. A bar with nothing after it
    has open ground past its end, and the right gutter was sized for the widest
    of those numbers. A segment of a pile has the next segment there, so its
    number goes inside — and only if every segment can hold its own; all or none.
    """
    size = theme.scale["label"]
    gap = theme.edge.clearance
    labels: list[Primitive] = []
    for series, amount, (low, upper, high, lower) in numbers:
        text = _printed(amount, decimals)
        extents = measurer.measure(text, theme.font.default, size)
        if extents.height > lower - upper:
            return ()  # the bars are thinner than a line of text
        y = (upper + lower) / 2 + (extents.ascent - extents.descent) / 2
        if series.stack:
            if extents.width + 2 * gap > high - low:
                return ()
            x, anchor = (low + high) / 2, "middle"
        else:
            x, anchor = high + gap, "start"
        labels.append(
            TextRun(
                series.role,
                x=x,
                y=y,
                text=text,
                level="label",
                font=theme.font.default,
                anchor=anchor,
            )
        )
    return tuple(labels)
