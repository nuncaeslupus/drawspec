"""The `walk` kind: made-up paths of a random process from one start.

Brownian motion with drift, a price that multiplies, a coin walked one up or one down.
**The paths are drawn by chance from the model, not from data**, so the axes carry names
and never numbers: there is nothing true to read off them. The chance is seeded, so one
document always draws one picture; another `seed` is another set of paths.

`mean` draws the average path, dashed; `spread` shades one standard deviation either
side of it. Both are the model's own, not the average of the paths shown.

The shading comes first, then the average, then each path with its name at its end.
"""

from __future__ import annotations

import math
import random
from typing import Final

from drawspec.kinds.plotting import LINE_ROLES, Page, Point, pushed_apart, rounded
from drawspec.scene import Ellipse, Item, Path, Polygon, Scene, TextRun
from drawspec.schema import Document
from drawspec.schema._maths import Walk
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme

ASPECT: Final = 0.5
"""The plot's height as a share of its width."""

#: Lengths in units.
GAP: Final = 6.0
DOT: Final = 3.0
HEADROOM: Final = 10.0

#: How strongly the spread is shaded, of the page's ink.
SPREAD_TONE: Final = 0.08

#: The lines the paths take in turn; the average's own is the dashed one.
PATH_ROLES: Final = tuple(role for role in LINE_ROLES if role in ("flow", "strong", "link"))


def paths(walk: Walk) -> list[list[float]]:
    """Every path's heights, from the start to the last step."""
    chance = random.Random(walk.seed)  # noqa: S311 - a picture, not a secret
    found: list[list[float]] = []
    dt = 1 / walk.steps
    for _ in walk.paths:
        level = [walk.start]
        for _ in range(walk.steps):
            here = level[-1]
            if walk.model == "coin":
                level.append(here + (1 if chance.random() < 0.5 else -1))
                continue
            shock = walk.volatility * math.sqrt(dt) * chance.gauss(0.0, 1.0)
            if walk.model == "brownian":
                level.append(here + walk.drift * dt + shock)
            else:
                level.append(here * math.exp((walk.drift - walk.volatility**2 / 2) * dt + shock))
        found.append(level)
    return found


def expected(walk: Walk, t: float) -> tuple[float, float, float]:
    """The average at `t` (0 to 1), and one standard deviation under and over."""
    if walk.model == "coin":
        wide = math.sqrt(t * walk.steps)
        return walk.start, walk.start - wide, walk.start + wide
    if walk.model == "brownian":
        middle, wide = walk.start + walk.drift * t, walk.volatility * math.sqrt(t)
        return middle, middle - wide, middle + wide
    middle = walk.start * math.exp(walk.drift * t)
    log = math.log(walk.start) + (walk.drift - walk.volatility**2 / 2) * t
    wide = walk.volatility * math.sqrt(t)
    return middle, math.exp(log - wide), math.exp(log + wide)


def walk_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as random paths over two named axes."""
    assert document.walk is not None  # noqa: S101 - type narrowing only
    walk = document.walk
    page = Page(document, theme, measurer)
    unit = page.unit
    levels = paths(walk)
    times = [i / walk.steps for i in range(walk.steps + 1)]
    average = [expected(walk, t) for t in times]
    names = [path.text for path in walk.paths]
    if walk.mean is not None:
        names.append(walk.mean)
    blocks = [page.block(name, page.width * 0.22, "body") if name else None for name in names]
    reach = max((block.width for block in blocks if block), default=0.0)
    line = measurer.measure("0", theme.font.default, theme.scale["body"])
    left = line.height + GAP * unit if walk.up else GAP * unit
    right = page.width - (reach + GAP * unit if reach else 0.0)
    high = (right - left) * ASPECT

    values = [value for level in levels for value in level]
    if walk.mean is not None:
        values += [middle for middle, _, _ in average]
    if walk.spread:
        values += [value for _, low, top in average for value in (low, top)]
    low, top = min(values), max(values)
    if top - low < 1e-9 * max(1.0, abs(top)):
        low, top = low - 1, top + 1
    scale = high / (top - low)

    def at(t: float, value: float) -> Point:
        return (left + t * (right - left), (top - value) * scale)

    bottom = high + HEADROOM * unit
    page.arrow([(left, bottom), (left, -HEADROOM * unit)])
    page.arrow([(left, bottom), (right, bottom)])
    if walk.across:
        page.write(walk.across, (left + right) / 2, bottom + GAP * unit, up="top", level="body")
    if walk.up:
        page.add(
            TextRun(
                "step",
                x=round(line.ascent, 3),
                y=round(bottom / 2, 3),
                text=walk.up,
                font=theme.font.default,
                anchor="middle",
                rotate=-90,
            )
        )
        page.words.append((0.0, bottom / 2, line.height, bottom / 2))
    if walk.spread:
        item = Item.entry("spread", "spread")
        edge = [at(t, over) for t, (_, _, over) in zip(times, average, strict=True)]
        edge += [
            at(t, under) for t, (_, under, _) in reversed(list(zip(times, average, strict=True)))
        ]
        page.add(
            Polygon(
                "step",
                points=rounded(edge),
                fill="solid",
                fill_colour="currentColor",
                fill_opacity=SPREAD_TONE,
                region=True,
            ),
            item=item,
        )
    ends = [at(1.0, level[-1])[1] for level in levels]
    if walk.mean is not None:
        ends.append(at(1.0, average[-1][0])[1])
    heights = [block.height if block else 0.0 for block in blocks]
    shown = [index for index, block in enumerate(blocks) if block]
    placed = dict(
        zip(
            shown,
            pushed_apart([ends[i] for i in shown], [heights[i] for i in shown], unit),
            strict=True,
        )
    )
    order = [*range(len(levels), len(names)), *range(len(levels))]
    for index in order:
        mean = index == len(levels)
        item = (
            Item.entry("mean", "mean")
            if mean
            else Item.entry("path", walk.paths[index].id or index)
        )
        heightsof = [middle for middle, _, _ in average] if mean else levels[index]
        role = "aside" if mean else PATH_ROLES[index % len(PATH_ROLES)]
        points = rounded(at(t, value) for t, value in zip(times, heightsof, strict=True))
        page.add(Path(role, points=points), item=item)
        block = blocks[index]
        if block:
            page.write(
                block, right + GAP * unit, placed[index], across="start", level="body", item=item
            )
    x, y = at(0.0, walk.start)
    page.add(
        Ellipse(
            "step",
            cx=x,
            cy=y,
            rx=DOT * unit,
            ry=DOT * unit,
            fill="solid",
            fill_colour="currentColor",
        )
    )
    return page.scene()
