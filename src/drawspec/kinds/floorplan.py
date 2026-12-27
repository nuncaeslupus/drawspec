"""The `floorplan` kind: a house's rooms, with their doors, windows and furniture.

`drawspec.floors` works the floor out in metres from the rooms' areas and
arrangement; this module draws it, and decides only what a drawing decides:

**Walls** are solid, the ones round the house twice as thick as the partitions, as
every published plan draws them, so the rooms read before anything in them does.

**Doors** are gaps in the wall with the leaf standing open and the arc it sweeps;
**windows** are the two faces of the wall with the pane between.

**Furniture** is drawn from above in the thinnest line, at its real size. It is
ground: a room's name is never written over it.

**Names** go where the room has the most clear floor, nearest its middle. A room's
furniture is arranged with that in mind: of the ways to place it that work, the one
chosen leaves the name a place.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from drawspec import floors
from drawspec.errors import FitError
from drawspec.floors import INNER_WALL, OUTER_WALL, FloorRoom, Opening, Placed, Plan
from drawspec.kinds.treemap import bold
from drawspec.scene import (
    Item,
    Path,
    Polygon,
    Primitive,
    Scene,
    TextLine,
    centred_lines,
    tag_since,
)
from drawspec.schema import Document
from drawspec.text.measure import TextMeasurer
from drawspec.text.wrap import TextBlock, wrap
from drawspec.theme import Theme

WALL_ROLE: Final = "step"
#: Furniture, a door's arc and a terrace's edge: the thinnest solid line.
THIN_ROLE: Final = "link"
LEAF_ROLE: Final = "flow"
#: What is overhead or shut away: an arch, a garage door.
HIDDEN_ROLE: Final = "aside"

#: The most a metre may be drawn, so a studio is not blown up into a poster: this, or
#: this many times the body type where a theme's is large.
METRE_MOST: Final = 72.0
METRE_MOST_TYPE: Final = 6.5

#: Room beside the plan for the compass, in units, and the compass's half height.
COMPASS_ROOM: Final = 64.0
COMPASS_REACH: Final = 16.0

#: How finely a room is searched for a place for its name.
_GRID: Final = 14

Point = tuple[float, float]
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class FloorplanDrawing:
    """The finished geometry, for tests and the scene."""

    scene: Scene
    plan: Plan
    metre: float
    """Units to a metre."""

    names: tuple[Box, ...] = ()
    """Each named room's words, in final coordinates."""

    furniture: tuple[tuple[Placed, ...], ...] = ()
    """Each room's pieces, in metres."""


def floorplan_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as a floor plan."""
    return floorplan_drawing(document, theme, measurer).scene


# --------------------------------------------------------------------------
# Furniture, seen from above
# --------------------------------------------------------------------------

Shape = tuple[tuple[Point, ...], bool]
"""Points in the piece's own frame, and whether they close."""


def _box(u0: float, v0: float, u1: float, v1: float) -> Shape:
    return ((u0, v0), (u1, v0), (u1, v1), (u0, v1)), True


def _line(*points: Point) -> Shape:
    return points, False


def _oval(u: float, v: float, ru: float, rv: float) -> Shape:
    turn = [math.radians(15 * step) for step in range(24)]
    return tuple((u + ru * math.cos(a), v + rv * math.sin(a)) for a in turn), True


def _bed(w: float, d: float, pillows: int) -> list[Shape]:
    each = w / pillows
    heads = [_box(each * i + 0.1, 0.1, each * (i + 1) - 0.1, 0.45) for i in range(pillows)]
    return [_box(0, 0, w, d), *heads, _line((0, 0.62), (w, 0.62))]


def _table(w: float, d: float) -> list[Shape]:
    """A table with chairs along both long sides."""
    chair, tuck = 0.42, 0.36
    count = max(1, int((w - 0.1) / 0.6))
    seats: list[Shape] = []
    for i in range(count):
        middle = w * (i + 0.5) / count
        for v0, v1 in ((0.0, tuck), (d - tuck, d)):
            seats.append(_box(middle - chair / 2, v0, middle + chair / 2, v1))
    return [_box(0, 0.42, w, d - 0.42), *seats]


def _counter(w: float, d: float) -> list[Shape]:
    sink, hob = w * 0.3, w * 0.75
    rings = [
        _oval(hob + du, d / 2 + dv, 0.085, 0.085) for du in (-0.14, 0.14) for dv in (-0.13, 0.13)
    ]
    return [
        _box(0, 0, w, d),
        _box(sink - 0.27, 0.12, sink + 0.27, d - 0.1),
        _box(hob - 0.29, 0.05, hob + 0.29, d - 0.05),
        *rings,
    ]


def _car(w: float, d: float) -> list[Shape]:
    body = (
        (0.25, 0.0),
        (w - 0.25, 0.0),
        (w, 0.3),
        (w, d - 0.2),
        (w - 0.2, d),
        (0.2, d),
        (0.0, d - 0.2),
        (0.0, 0.3),
    )
    return [
        (body, True),
        (((0.15, d * 0.32), (w - 0.15, d * 0.32), (w - 0.3, d * 0.42), (0.3, d * 0.42)), True),
        (((0.3, d * 0.78), (w - 0.3, d * 0.78), (w - 0.2, d * 0.87), (0.2, d * 0.87)), True),
    ]


def _stairs(w: float, d: float) -> list[Shape]:
    count = max(6, round(w / 0.27))
    treads = [_line((w * i / count, 0), (w * i / count, d)) for i in range(1, count)]
    tip = w - 0.12
    return [
        _box(0, 0, w, d),
        *treads,
        _line((0.12, d / 2), (tip, d / 2)),
        _line((tip - 0.18, d / 2 - 0.13), (tip, d / 2), (tip - 0.18, d / 2 + 0.13)),
    ]


def _foliage(w: float, d: float) -> list[Shape]:
    leaves = 8
    points = []
    for step in range(48):
        a = math.radians(7.5 * step)
        reach = 0.42 + 0.08 * math.cos(leaves * a)
        points.append((w / 2 + w * reach * math.cos(a), d / 2 + d * reach * math.sin(a)))
    return [(tuple(points), True), _oval(w / 2, d / 2, w * 0.1, d * 0.1)]


_GLYPHS: Final[dict[str, Callable[[float, float], list[Shape]]]] = {
    "bed": lambda w, d: _bed(w, d, 2),
    "single-bed": lambda w, d: _bed(w, d, 1),
    "wardrobe": lambda w, d: [
        _box(0, 0, w, d),
        _line((0.06, d / 2), (w - 0.06, d / 2)),
        *(
            _line((u, d / 2 - 0.17), (u, d / 2 + 0.17))
            for u in (w * (i + 1) / (round(w / 0.2) + 1) for i in range(round(w / 0.2)))
        ),
    ],
    "desk": lambda w, d: [
        _box(0, 0, w, 0.65),
        _box(w / 2 - 0.23, 0.72, w / 2 + 0.23, d),
    ],
    "bookcase": lambda w, d: [
        _box(0, 0, w, d),
        *(_line((w * i / 4, 0), (w * i / 4, d)) for i in range(1, 4)),
    ],
    "sofa": lambda w, d: [
        _box(0, 0, w, d),
        _box(0.2, 0.25, w / 2, d),
        _box(w / 2, 0.25, w - 0.2, d),
    ],
    "armchair": lambda w, d: [_box(0, 0, w, d), _box(0.18, 0.22, w - 0.18, d)],
    "tv": lambda w, d: [_box(0, 0, w, d), _box(0.15, d * 0.4, w - 0.15, d * 0.62)],
    "fireplace": lambda w, d: [
        _box(0, 0, w, d),
        (((0.2, d), (0.38, 0.12), (w - 0.38, 0.12), (w - 0.2, d)), False),
    ],
    "table": _table,
    "counter": _counter,
    "island": lambda w, d: [_box(0, 0, w, d)],
    "fridge": lambda w, d: [
        _box(0, 0, w, d),
        _line((0, d - 0.1), (w, d - 0.1)),
        _line((w - 0.12, d - 0.1), (w - 0.12, d)),
    ],
    "washer": lambda w, d: [_box(0, 0, w, d), _oval(w / 2, d / 2, 0.2, 0.2)],
    "toilet": lambda w, d: [
        _box(0, 0, w, 0.2),
        _oval(w / 2, 0.2 + (d - 0.2) / 2, w * 0.42, (d - 0.2) / 2),
    ],
    "basin": lambda w, d: [_box(0, 0, w, d), _oval(w / 2, d * 0.54, w * 0.34, d * 0.3)],
    "shower": lambda w, d: [
        _box(0, 0, w, d),
        _line((0, 0), (w, d)),
        _line((w, 0), (0, d)),
        _oval(w / 2, d / 2, 0.07, 0.07),
    ],
    "bath": lambda w, d: [
        _box(0, 0, w, d),
        _box(0.09, 0.09, w - 0.09, d - 0.09),
        _oval(0.28, d / 2, 0.05, 0.05),
    ],
    "stairs": _stairs,
    "plant": _foliage,
    "tree": _foliage,
    "car": _car,
}


def _placed_shapes(piece: Placed) -> list[Shape]:
    """A piece's lines in metres, turned so that its back is to its wall."""
    left, top, right, bottom = piece.box
    along = piece.back in ("top", "bottom")
    w, d = (right - left, bottom - top) if along else (bottom - top, right - left)

    def turned(point: Point) -> Point:
        u, v = point
        if piece.back == "top":
            return (left + u, top + v)
        if piece.back == "bottom":
            return (right - u, bottom - v)
        if piece.back == "left":
            return (left + v, bottom - u)
        return (right - v, top + u)

    return [
        (tuple(turned(point) for point in points), closed)
        for points, closed in _GLYPHS[piece.name](w, d)
    ]


# --------------------------------------------------------------------------
# Doors and windows
# --------------------------------------------------------------------------


def _opening_shapes(hole: Opening) -> list[tuple[str, tuple[Point, ...], bool]]:
    """What is drawn in and beside a gap in a wall: role, points, and whether closed."""

    def at(along: float, off: float) -> Point:
        return (along, hole.at + off) if hole.across else (hole.at + off, along)

    start, end, half = hole.start, hole.end, hole.thickness / 2

    def pane(low: float, high: float, a: float, b: float) -> tuple[Point, ...]:
        return (at(low, a), at(high, a), at(high, b), at(low, b))

    if hole.type == "window":
        return [
            (THIN_ROLE, pane(start, end, -half, half), True),
            (THIN_ROLE, (at(start, 0), at(end, 0)), False),
        ]
    if hole.type == "open":
        return []
    if hole.type == "arch":
        return [
            (HIDDEN_ROLE, (at(start, -half), at(end, -half)), False),
            (HIDDEN_ROLE, (at(start, half), at(end, half)), False),
        ]
    if hole.type == "garage":
        return [(HIDDEN_ROLE, pane(start, end, -half * 0.5, half * 0.5), True)]
    if hole.type == "sliding":
        middle, lap = (start + end) / 2, 0.08
        thick = min(half, 0.06)
        return [
            (THIN_ROLE, pane(start, middle + lap, -thick, 0), True),
            (THIN_ROLE, pane(middle - lap, end, 0, thick), True),
        ]

    # A leaf stands open at a right angle, on the face of the wall it opens from,
    # and its arc comes round to where it closes.
    way = hole.into
    face = way * half

    def leaf(hinge: float, shut: float) -> list[tuple[str, tuple[Point, ...], bool]]:
        reach = shut - hinge
        turn = [math.radians(90 * step / 12) for step in range(13)]
        arc = tuple(
            at(hinge + reach * math.sin(a), face + way * abs(reach) * math.cos(a)) for a in turn
        )
        return [
            (LEAF_ROLE, (at(hinge, face), at(hinge, face + way * abs(reach))), False),
            (THIN_ROLE, arc, False),
        ]

    if hole.type == "double":
        middle = (start + end) / 2
        return leaf(start, middle) + leaf(end, middle)
    return leaf(start, end) if hole.hinge_at_start else leaf(end, start)


def _wall_boxes(plan: Plan) -> list[Box]:
    """The solid pieces of every wall, its openings cut out, its corners filled."""
    found: list[Box] = []
    for run in plan.walls:
        half = (INNER_WALL if run.two else OUTER_WALL) / 2
        parts = [(run.start - half, run.end + half)]
        for hole in plan.openings:
            if hole.across != run.across or abs(hole.at - run.at) > floors.EPSILON:
                continue
            if hole.end <= run.start or hole.start >= run.end:
                continue
            parts = [
                part
                for low, high in parts
                for part in ((low, min(high, hole.start)), (max(low, hole.end), high))
                if part[1] - part[0] > floors.EPSILON
            ]
        for low, high in parts:
            if high - low < half + floors.EPSILON:
                continue  # Only the corner's overlap is left: the wall itself is gone.
            if run.across:
                found.append((low, run.at - half, high, run.at + half))
            else:
                found.append((run.at - half, low, run.at + half, high))
    return found


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------


def _apart(one: Box, two: Box) -> bool:
    return one[2] <= two[0] or two[2] <= one[0] or one[3] <= two[1] or two[3] <= one[1]


def _name_place(
    inside: Sequence[Box], taken: Sequence[Box], wide: float, deep: float
) -> tuple[float, Box] | None:
    """The clear place for a name nearest the room's middle, and how far off it is."""
    whole = max(inside, key=lambda box: (box[2] - box[0]) * (box[3] - box[1]))
    best: tuple[float, Box] | None = None
    for part in inside:
        left, top, right, bottom = part
        spare_x, spare_y = right - left - wide, bottom - top - deep
        if spare_x < 0 or spare_y < 0:
            continue
        for i in range(_GRID + 1):
            for j in range(_GRID + 1):
                x, y = left + spare_x * i / _GRID, top + spare_y * j / _GRID
                box = (x, y, x + wide, y + deep)
                off = abs(x + wide / 2 - (whole[0] + whole[2]) / 2) + abs(
                    y + deep / 2 - (whole[1] + whole[3]) / 2
                )
                if best is not None and off >= best[0] - floors.EPSILON:
                    continue
                if all(_apart(box, other) for other in taken):
                    best = (off, box)
    return best


def _written(area: float) -> str:
    """An area as a person would write it: `24`, `4.5`."""
    return f"{area:.0f}" if area >= 10 else f"{area:.1f}".removesuffix(".0")


# --------------------------------------------------------------------------
# The drawing
# --------------------------------------------------------------------------


def floorplan_drawing(document: Document, theme: Theme, measurer: TextMeasurer) -> FloorplanDrawing:
    """Work the floor out, then draw it as large as the canvas allows.

    Raises:
        FitError: a room is too small for its name beside its furniture, at this
            type scale.
    """
    plan = floors.work_out(
        document.floor_rooms,
        document.floor_doors,
        document.floor_layout,
        across=document.floor_across,
        total=document.floor_area,
        units=document.floor_units,
    )
    width = document.width if document.width else theme.canvas.width
    beside = COMPASS_ROOM if document.floor_north else 0.0
    most = max(METRE_MOST, METRE_MOST_TYPE * theme.scale["body"])
    metre = min((width - 2 * beside - 2.0) / (plan.width + OUTER_WALL), most)
    if document.height:
        metre = min(metre, (document.height - 2.0) / (plan.depth + OUTER_WALL))
    if metre <= 0:
        raise FitError(
            f"{width:.0f} units leave no room for a plan"
            + (" beside its north arrow" if document.floor_north else "")
            + ". Give the diagram more width."
        )
    left = (width - plan.width * metre) / 2
    top = OUTER_WALL / 2 * metre + 1.0

    def at(point: Point) -> Point:
        return (left + point[0] * metre, top + point[1] * metre)

    def stroke(role: str, points: Sequence[Point], closed: bool) -> Path:
        # Closed by coming back to its start: a line has no inside to fill.
        around = (*points, points[0]) if closed else points
        return Path(role, points=tuple(at(point) for point in around))

    def framed(box: Box) -> tuple[Point, ...]:
        x0, y0, x1, y1 = box
        return (at((x0, y0)), at((x1, y0)), at((x1, y1)), at((x0, y1)))

    primitives: list[Primitive] = []
    for wall in _wall_boxes(plan):
        primitives.append(
            Polygon(
                WALL_ROLE,
                points=framed(wall),
                fill="solid",
                fill_colour="currentColor",
                region=True,
            )
        )
    for hole in plan.openings:
        if hole.type == "window":
            primitives += [
                stroke(role, points, closed) for role, points, closed in _opening_shapes(hole)
            ]
    for edge in plan.edges:
        ends = (
            ((edge.start, edge.at), (edge.end, edge.at))
            if edge.across
            else ((edge.at, edge.start), (edge.at, edge.end))
        )
        primitives.append(stroke(THIN_ROLE, ends, False))

    names: list[Box] = []
    furniture: list[tuple[Placed, ...]] = []
    for room in document.floor_rooms:
        drawn = len(primitives)
        tone = 0.0
        if room.role == "emphasis":
            tone = theme.mark.ramp[0]
        elif room.type == "outdoor":
            tone = theme.frames.tone
        if tone:
            for box in floors.floor(plan, room.id):
                primitives.append(
                    Polygon(
                        WALL_ROLE,
                        points=framed(box),
                        fill="solid",
                        fill_colour="currentColor",
                        fill_opacity=tone,
                        region=True,
                    )
                )
        block = _name(room, plan, document, theme, measurer, metre)
        pieces, place = _furnished(room, plan, block, metre, theme)
        furniture.append(pieces)
        for piece in pieces:
            for points, closed in _placed_shapes(piece):
                primitives.append(stroke(THIN_ROLE, points, closed))
        if block is not None and place is not None:
            x, y = at(((place[0] + place[2]) / 2, (place[1] + place[3]) / 2))
            y -= block.height / 2
            primitives += centred_lines(block, x, y, WALL_ROLE, "body")
            names.append((x - block.width / 2, y, x + block.width / 2, y + block.height))
        if len(primitives) == drawn and room.type != "void":
            primitives += [_unseen(framed(box)) for box in floors.floor(plan, room.id)]
        tag_since(primitives, drawn, Item.entry("room", room.id))
    for hole in sorted((h for h in plan.openings if h.door >= 0), key=lambda h: h.door):
        drawn = len(primitives)
        door = document.floor_doors[hole.door]
        primitives += [
            stroke(role, points, closed) for role, points, closed in _opening_shapes(hole)
        ]
        if len(primitives) == drawn:
            half = hole.thickness / 2
            gap = (hole.start, hole.at - half, hole.end, hole.at + half)
            primitives.append(
                _unseen(framed(gap if hole.across else (gap[1], gap[0], gap[3], gap[2])))
            )
        item = Item(
            f"door:{hole.door}",
            touches=tuple(
                f"room:{end}" for end in (door.source, door.target) if end != floors.OUTSIDE
            ),
            id=f"{door.source}->{door.target}",
            derived=True,
        )
        tag_since(primitives, drawn, item)
    height = (plan.depth + OUTER_WALL) * metre + 2.0
    if document.floor_north:
        x = left + (plan.width + OUTER_WALL / 2) * metre + COMPASS_ROOM / 2 + 4.0
        y = top + COMPASS_REACH + 14.0
        primitives += _compass(document.floor_north, x, y, theme, measurer)
        height = max(height, y + COMPASS_REACH + 5.0 + 2 * theme.scale["label"])

    return FloorplanDrawing(
        scene=Scene(
            width=width,
            height=height,
            primitives=tuple(primitives),
            title=document.title,
            description=document.description,
        ),
        plan=plan,
        metre=metre,
        names=tuple(names),
        furniture=tuple(furniture),
    )


def _unseen(points: tuple[Point, ...]) -> Polygon:
    """An extent with no ink, so that an item with nothing to draw still has its group."""
    return Polygon(WALL_ROLE, points=points, fill="none", region=True)


def _name(
    room: FloorRoom,
    plan: Plan,
    document: Document,
    theme: Theme,
    measurer: TextMeasurer,
    metre: float,
) -> TextBlock | None:
    """A room's words wrapped to its width: its name, then its area when asked for."""
    if not room.text or room.type == "void":
        return None
    widest = max(box[2] - box[0] for box in floors.inside(plan, room.id)) * metre
    text = room.text
    if room.role == "emphasis":
        text = "\n".join(bold(part) for part in text.split("\n"))
    if document.floor_areas:
        unit = "ft²" if document.floor_units == "ft" else "m²"
        text += f"\n{_written(plan.areas[room.id])} {unit}"
    try:
        return wrap(text, max(widest - 10.0, 1.0), measurer, theme=theme, level="body", lead=False)
    except FitError as error:
        raise FitError(
            f"the room {room.text!r} is {widest:.0f} units wide, and its name has a word wider "
            f"than that. Give the room more area, or shorten the name."
        ) from error


def _furnished(
    room: FloorRoom, plan: Plan, block: TextBlock | None, metre: float, theme: Theme
) -> tuple[tuple[Placed, ...], Box | None]:
    """The room's furniture and its name's place, chosen together."""
    options = floors.arrangements(plan, room)
    if block is None:
        return options[0][1], None
    margin = 5.0 / metre
    wide, deep = block.width / metre + 2 * margin, block.height / metre + 2 * margin
    inside = floors.inside(plan, room.id)
    swings = [
        swing
        for hole in plan.openings
        if room.id == hole.rooms[1 if hole.into > 0 else 0] and (swing := hole.swing()) is not None
    ]
    best: tuple[float, tuple[Placed, ...], Box] | None = None
    for cost, pieces in options:
        if best is not None and cost >= best[0]:
            break
        found = _name_place(inside, [*swings, *(one.box for one in pieces)], wide, deep)
        if found is not None and (best is None or cost + found[0] < best[0]):
            best = (cost + found[0], pieces, found[1])
    if best is None:
        with_what = f" beside its {', '.join(room.furniture)}" if room.furniture else ""
        raise FitError(
            f"the room {room.text!r} has no clear place for its name{with_what}. Give it more "
            f"area, shorten the name, or leave a piece of furniture out."
        )
    return best[1], best[2]


def _compass(
    north: str, x: float, y: float, theme: Theme, measurer: TextMeasurer
) -> list[Primitive]:
    """An arrow to the north, its letter beyond the tip."""
    ux, uy = {"top": (0, -1), "bottom": (0, 1), "left": (-1, 0), "right": (1, 0)}[north]
    reach, half = COMPASS_REACH, COMPASS_REACH * 0.5

    def point(along: float, off: float) -> Point:
        return (x + ux * along - uy * off, y + uy * along + ux * off)

    size = theme.scale["label"]
    letter = measurer.measure("N", theme.font.default, size)
    away = reach + 5.0 + letter.ascent / 2
    tip = point(away, 0.0)
    block = wrap("N", 100.0, measurer, theme=theme, level="label", lead=False)
    lines: tuple[TextLine, ...] = centred_lines(
        block, tip[0], tip[1] - block.height / 2, WALL_ROLE, "label"
    )
    return [
        Path(
            THIN_ROLE,
            points=(point(reach, 0), point(-reach, half), point(-reach * 0.6, 0)),
        ),
        Polygon(
            WALL_ROLE,
            points=(point(reach, 0), point(-reach * 0.6, 0), point(-reach, -half)),
            fill="solid",
            fill_colour="currentColor",
            region=True,
        ),
        *lines,
    ]


__all__ = ["FloorplanDrawing", "floorplan_drawing", "floorplan_scene"]
