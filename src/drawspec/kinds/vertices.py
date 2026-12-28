"""The `vertices` kind: a graph as graph theory means it, circles and the lines between.

No layers and no reading order, which is what tells it from a `flow`: the circles are
spread so that each stands near what it is joined to and few lines cross, or put on a
ring in the order written. **A weight is written on its line and is never its length.**

`shortest` works the lightest route out and draws it heavy. `chain` makes it a Markov
chain: directed, a loop where a state may stay, two arrows bowed apart where a pair of
states move both ways, and each state's probabilities checked to add up to one.

The spreading is stress majorisation from a few fixed starts, the one with the fewest
crossings kept; only sums, products and square roots, so every machine draws the same.

Each vertex is an item and each edge `<from>-><to>` another.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from itertools import combinations
from typing import Final

from drawspec.errors import FitError
from drawspec.kinds.automaton import (
    LOOP_REACH,
    Circle,
    _label_size,
    _Placer,
    _segment_distance,
    _segments_cross,
)
from drawspec.kinds.common import painted
from drawspec.kinds.plotting import Page, Point, rounded
from drawspec.routing import Label, label_primitives
from drawspec.scene import Ellipse, Item, Path, Scene
from drawspec.schema import Document
from drawspec.schema._maths import Vertices
from drawspec.schema.kind_vertices import shortest_route
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme

#: Lengths in units, a unit being the body size over eleven.
NAME_AIR: Final = 5.0
RADIUS_MIN: Final = 13.0
GAP: Final = 6.0
KEY_GAP: Final = 18.0

#: How far apart the nearest circles stand, in radii, tried in turn: more room is what
#: every refusal of a line or a weight asks for.
SPREADS: Final = (5.6, 6.8, 8.2, 10.0)

#: A ring is what a directed graph of this many vertices is drawn on unless told.
RING_MAX: Final = 6

#: Rounds of majorisation, and how many starts are tried.
ROUNDS: Final = 70
STARTS: Final = 14

#: Each group's fill in turn, and how much of it shows.
GROUP_FILLS: Final = (("solid", 0.4), ("solid", 0.12), ("hatch", 1.0), ("dots", 1.0))


def ring(count: int) -> list[Point]:
    """`count` places on a circle of radius 1, the first at the top, clockwise."""
    return [
        (
            round(math.sin(2 * math.pi * i / count), 6),
            round(-math.cos(2 * math.pi * i / count), 6),
        )
        for i in range(count)
    ]


def _distances(count: int, joined: Sequence[tuple[int, int]]) -> list[list[float]]:
    """How many edges apart every two vertices are; unjoined parts stand well apart."""
    far = [[0.0 if i == j else math.inf for j in range(count)] for i in range(count)]
    for i, j in joined:
        far[i][j] = far[j][i] = 1.0
    for k in range(count):
        for i in range(count):
            for j in range(count):
                far[i][j] = min(far[i][j], far[i][k] + far[k][j])
    longest = max((d for row in far for d in row if d < math.inf), default=1.0)
    return [[d if d < math.inf else longest + 1.5 for d in row] for row in far]


def _settled(places: list[Point], far: Sequence[Sequence[float]]) -> list[Point]:
    """`places` moved until each pair is about as far apart as its edges say."""
    count = len(places)
    for _ in range(ROUNDS):
        for i in range(count):
            x = y = weight = 0.0
            for j in range(count):
                if i == j:
                    continue
                want = far[i][j]
                dx, dy = places[i][0] - places[j][0], places[i][1] - places[j][1]
                apart = math.sqrt(dx * dx + dy * dy) or 1e-6
                w = 1 / (want * want)
                x += w * (places[j][0] + want * dx / apart)
                y += w * (places[j][1] + want * dy / apart)
                weight += w
            if weight:
                places[i] = (x / weight, y / weight)
    return places


def _cost(places: Sequence[Point], joined: Sequence[tuple[int, int]]) -> tuple[float, float]:
    """What is wrong with a layout: crossings and lines past circles, then its unevenness."""
    crossed = sum(
        1
        for (a, b), (c, d) in combinations(joined, 2)
        if len({a, b, c, d}) == 4 and _segments_cross(places[a], places[b], places[c], places[d])
    )
    grazed = sum(
        1
        for a, b in joined
        for k, place in enumerate(places)
        if k not in (a, b) and _segment_distance(place, places[a], places[b]) < 0.35
    )
    lengths = [math.dist(places[a], places[b]) for a, b in joined] or [1.0]
    nearest = min((math.dist(p, q) for p, q in combinations(places, 2)), default=1.0)
    uneven = max(lengths) / max(nearest, 1e-6)
    return crossed + 2 * grazed, round(uneven, 4)


def spread(count: int, joined: Sequence[tuple[int, int]]) -> list[Point]:
    """Places for `count` vertices, joined ones near, few lines crossing, wide not tall."""
    if count == 1:
        return [(0.0, 0.0)]
    far = _distances(count, joined)
    best: tuple[tuple[float, float], list[Point]] | None = None
    circle = ring(count)
    for start in range(STARTS):
        # Different orders round the ring: every step size that visits each place once.
        step = 1 + start
        order = sorted(range(count), key=lambda i, step=step: ((i * step) % count, i))  # type: ignore[misc]
        size = 0.4 * count
        places = [(0.0, 0.0)] * count
        for place, vertex in enumerate(order):
            # A little off the circle, so that a balanced start is not a stuck one.
            nudge = 1 + 0.05 * ((vertex * 7 + start) % 5)
            places[vertex] = (circle[place][0] * size * nudge, circle[place][1] * size * nudge)
        places = [(round(x, 6), round(y, 6)) for x, y in _settled(places, far)]
        cost = _cost(places, joined)
        if best is None or cost < best[0]:
            best = (cost, places)
    assert best is not None  # noqa: S101 - type narrowing only
    return _laid_wide(best[1])


def _laid_wide(places: Sequence[Point]) -> list[Point]:
    """`places` turned so that they are longest across, the first vertex to the left."""
    n = len(places)
    mx, my = sum(x for x, _ in places) / n, sum(y for _, y in places) / n
    centred = [(x - mx, y - my) for x, y in places]
    xx = sum(x * x for x, _ in centred)
    yy = sum(y * y for _, y in centred)
    xy = sum(x * y for x, y in centred)
    turn = round(math.atan2(2 * xy, xx - yy) / 2, 6) if abs(xy) + abs(xx - yy) > 1e-6 else 0.0
    c, s = math.cos(turn), math.sin(turn)
    turned = [(c * x + s * y, c * y - s * x) for x, y in centred]
    flip = -1 if turned[0][0] > 1e-6 else 1
    return [(round(flip * x, 5), round(flip * y, 5)) for x, y in turned]


def vertices_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as a graph.

    Raises:
        FitError: a line, a loop or a weight finds no clear place at any spacing that
            fits the canvas.
    """
    assert document.vertices is not None  # noqa: S101 - type narrowing only
    content = document.vertices
    unit = theme.scale["body"] / 11
    page = Page(document, theme, measurer)
    sans, body = theme.font.default, theme.scale["body"]
    line = measurer.measure("", sans, body)
    half = (line.ascent + line.descent) / 2
    radius = max(
        RADIUS_MIN * unit,
        *(
            math.hypot(measurer.measure(v.text, sans, body).width / 2, half * 0.7) + NAME_AIR * unit
            for v in content.vertices
        ),
    )
    index = {vertex.id: i for i, vertex in enumerate(content.vertices)}
    joined = sorted(
        {
            (min(a, b), max(a, b))
            for a, b in ((index[e.source], index[e.target]) for e in content.edges)
            if a != b
        }
    )
    count = len(content.vertices)
    on_ring = content.layout == "ring" or (
        content.layout == "auto" and content.directed and count <= RING_MAX
    )
    places = ring(count) if on_ring and count > 1 else spread(count, joined)
    nearest = min((math.dist(p, q) for p, q in combinations(places, 2)), default=1.0)
    refusal: FitError | None = None
    for apart in SPREADS:
        scale = apart * radius / nearest
        wide = (max(x for x, _ in places) - min(x for x, _ in places)) * scale + 2 * radius
        if wide > page.width:
            # The canvas ends it, but what fits exactly is still worth trying once.
            tight = (page.width - 2 * radius - 2 * LOOP_REACH * unit) / (wide - 2 * radius)
            if scale * tight * nearest < 2.6 * radius:
                break
            scale *= tight
        circles = {
            v.id: Circle(id=v.id, cx=x * scale, cy=y * scale, r=radius, name=v.text)
            for v, (x, y) in zip(content.vertices, places, strict=True)
        }
        try:
            return _drawn(page, content, circles, _placed(content, circles, theme, measurer))
        except FitError as error:
            refusal = error
            page = Page(document, theme, measurer)
        if wide > page.width:
            break
    raise refusal or FitError(
        f"{count} circles this wide do not fit {page.width:.0f} across. Shorten the names, or "
        f"give the document more `width`."
    )


def _weight(value: float | None) -> str:
    return "" if value is None else f"{value:g}".replace("-", "\N{MINUS SIGN}")


def _placed(
    content: Vertices, circles: Mapping[str, Circle], theme: Theme, measurer: TextMeasurer
) -> _Placer:
    """The lines, loops and weights round circles already placed, by `automaton`'s rules."""
    unit = theme.scale["body"] / 11
    placer = _Placer(circles, theme, unit, measurer)
    centre = next(iter(circles.values())).centre
    placer.start = (centre, centre)  # no start arrow: a point inside a circle meets nothing
    arrows = [(e.source, e.target, _weight(e.weight)) for e in content.edges]
    sizes = {words: _label_size(words, theme, measurer) for _, _, words in arrows}
    tallest = max((height for _, height in sizes.values()), default=0.0)
    placer.room = tallest + 10 * unit
    loops = [(source, words) for source, target, words in arrows if source == target]
    placer.place_loops(loops, sizes, placer.expected_landings(arrows))
    placer.place_arcs(arrows)
    for number, arc in enumerate(placer.arcs):
        if not arc.label:
            x, y = arc.points[len(arc.points) // 2]
            placer.labels[number] = Label("", "flow", x, y, 0.0, 0.0, 0.0, theme.font.default)
    placer.place_labels(sizes)
    return placer


def _drawn(page: Page, content: Vertices, circles: Mapping[str, Circle], placer: _Placer) -> Scene:
    theme, unit = page.theme, page.unit
    route = (
        shortest_route(list(content.edges), content.directed, *content.shortest)
        if content.shortest
        else ()
    )
    on_route = {end for i in route for end in (content.edges[i].source, content.edges[i].target)}
    numbers = {(e.source, e.target): i for i, e in enumerate(content.edges)}
    groups = list(dict.fromkeys(v.group for v in content.vertices if v.group))
    # The light lines first, so the heavy ones are whole where they cross.
    order = sorted(
        range(len(placer.arcs)),
        key=lambda i: (numbers[placer.arcs[i].source, placer.arcs[i].target] in route, i),
    )
    for position in order:
        arc, label = placer.arcs[position], placer.labels[position]
        number = numbers[arc.source, arc.target]
        edge = content.edges[number]
        item = Item.edge(number, edge.source, edge.target, edge.id)
        role = "strong" if edge.strong or number in route else "flow"
        if content.directed:
            page.arrow(arc.points, role, item)
        else:
            page.add(Path(role, points=rounded(arc.points)), item=item)
            page.keep_off(arc.points)
        if label.text:
            page.add(*label_primitives(label), item=item)
            page.words.append(label.box)
    for vertex in content.vertices:
        circle = circles[vertex.id]
        item = Item.node(vertex.id)
        role = "emphasis" if vertex.id in on_route else "step"
        shape = Ellipse(role, cx=circle.cx, cy=circle.cy, rx=circle.r, ry=circle.r)
        if vertex.group:
            shape = _filled(shape, theme, groups.index(vertex.group))
        page.add(shape, item=item)
        page.write(vertex.text, circle.cx, circle.cy, level="body", item=item)
    if groups:
        _key(page, groups, circles, unit)
    return page.scene()


def _filled(shape: Ellipse, theme: Theme, index: int) -> Ellipse:
    """`shape` in its group's fill: two tones, which a name reads over, then patterns."""
    fill, share = GROUP_FILLS[index]
    colour = theme.classes.fill_for(index)[1] or "currentColor"
    return painted(shape, fill, colour, share)


def _key(page: Page, groups: Sequence[str], circles: Mapping[str, Circle], unit: float) -> None:
    """Each group's fill beside its name, under the drawing."""
    r = 5 * unit
    blocks = [page.block(name, page.width) for name in groups]
    long = sum(2 * r + GAP * unit + block.width for block in blocks)
    long += KEY_GAP * unit * (len(groups) - 1)
    xs = [c.cx for c in circles.values()]
    points = [y for line in page.lines for _, y in line]
    y = max([c.cy + c.r for c in circles.values()] + points + [box[3] for box in page.words])
    y += KEY_GAP * unit + r
    x = (min(xs) + max(xs)) / 2 - long / 2
    for index, (block, name) in enumerate(zip(blocks, groups, strict=True)):
        item = Item.entry("group", name)
        swatch = Ellipse("step", cx=x + r, cy=y, rx=r, ry=r)
        page.add(_filled(swatch, page.theme, index), item=item)
        page.write(block, x + 2 * r + GAP * unit, y, across="start", item=item)
        x += 2 * r + GAP * unit + block.width + KEY_GAP * unit


__all__ = ["ring", "spread", "vertices_scene"]
