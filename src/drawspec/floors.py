"""A floor plan worked out from its rooms' areas and arrangement, in metres.

Nobody writes a coordinate. A document says which rooms are beside which, as rows
of names, and roughly how big each one is; everything else follows by arithmetic:

* **Rooms** tile a rectangle. A row's height is its rooms' area over the house's
  width, and a room's width is its share of its row, so areas hold and no gap can
  open. Walls that land within `SNAP` of each other are brought into line.
* **Doors** name the two rooms they join, and go on the wall those rooms share.
* **Windows** name a side of a room, and go on its outside wall there.
* **Furniture** is a name. Each piece has its real size, and `furnish` finds it a
  place against a wall that is clear of the doors, the windows it would block, and
  the other pieces.

This module knows no theme and draws nothing: `drawspec.schema` asks it whether a
document works out, and `drawspec.kinds.floorplan` draws what it returns.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import pairwise
from typing import Final

from drawspec import deadline

#: The four sides of a room, as they lie on the page.
SIDES: Final = ("top", "right", "bottom", "left")
OPPOSITE: Final = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}

#: The name a door gives the world beyond the walls.
OUTSIDE: Final = "outside"

#: How thick a wall is drawn, in metres: an outside wall, and a partition.
OUTER_WALL: Final = 0.2
INNER_WALL: Final = 0.1

#: Two walls this close, in metres, are one line: sizes are approximate, and a
#: 20 cm step between two rooms reads as a mistake.
SNAP: Final = 0.35
#: ... unless lining them up would change a room by more than this share.
SNAP_SHARE: Final = 0.15

#: The narrowest a room may come out, in metres: a passage one person can use.
ROOM_LEAST: Final = 0.8

#: The proportions tried, width over depth, when a document does not say how wide.
PROPORTIONS: Final = (1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.8, 2.0)

#: Each type of door's usual width, and the least it may shrink to on a short wall.
DOOR_WIDTHS: Final[Mapping[str, tuple[float, float]]] = {
    "hinged": (0.8, 0.6),
    "double": (1.4, 1.1),
    "sliding": (1.6, 0.8),
    "arch": (1.2, 0.7),
    "open": (0.0, 0.0),
    "garage": (2.4, 2.0),
}
FRONT_DOOR: Final = 0.9

#: What is left between an opening and the corner beside it, or the next opening.
JAMB: Final = 0.18
WINDOW_MOST: Final = 2.4
WINDOW_LEAST: Final = 0.4

FEET: Final = 0.3048

#: The most places in a layout, a room of several parts counting each, and how deep
#: its parentheses may go. A house of sixteen rooms uses a fraction of either.
PLACES_MOST: Final = 48
NESTED_MOST: Final = 8

EPSILON: Final = 1e-6

Box = tuple[float, float, float, float]
"""Left, top, right, bottom."""


class FloorError(ValueError):
    """A plan that does not work out, and the JSON pointer of what to change."""

    def __init__(self, pointer: str, message: str) -> None:
        super().__init__(message)
        self.pointer = pointer
        self.message = message


@dataclass(frozen=True)
class FloorRoom:
    """One room: its name, roughly how big it is, and what is in it."""

    id: str
    area: float
    text: str = ""
    type: str = "room"
    windows: tuple[str, ...] = ()
    furniture: tuple[str, ...] = ()
    role: str = "step"


@dataclass(frozen=True)
class FloorDoor:
    """A way between two rooms, or between a room and the outside."""

    source: str
    target: str
    type: str = "hinged"
    side: str = ""
    at: str = ""


@dataclass(frozen=True)
class Slot:
    """One room's place in the arrangement, or one of its places when it has several."""

    room: str
    share: float = 1.0
    row: int = 0


@dataclass(frozen=True)
class Split:
    """Places side by side (`across`), or one above another."""

    across: bool
    parts: tuple[Slot | Split, ...]


@dataclass(frozen=True)
class Cell:
    """A slot worked out: a rectangle of one room."""

    room: str
    box: Box


@dataclass(frozen=True)
class Stretch:
    """A straight run of boundary between two rooms (`""` is the outside).

    `one` is above or to the left of it, `two` below or to the right. `at` is its
    y when it runs `across` the page and its x when it runs down it.
    """

    across: bool
    at: float
    start: float
    end: float
    one: str
    two: str

    @property
    def length(self) -> float:
        return self.end - self.start


@dataclass(frozen=True)
class Opening:
    """A door or a window placed: its stretch of wall, and which way it opens."""

    across: bool
    at: float
    start: float
    end: float
    type: str
    thickness: float
    into: int = 1
    """+1 when it swings down or right, -1 when up or left."""

    hinge_at_start: bool = True
    door: int = -1
    """Its index in the document's doors, or -1 for a window."""

    rooms: tuple[str, str] = ("", "")

    def swing(self) -> Box | None:
        """The floor a hinged door sweeps, or None for one that sweeps none."""
        if self.type not in ("hinged", "double"):
            return None
        reach = (self.end - self.start) / (2 if self.type == "double" else 1)
        return self._band(self.into, reach + self.thickness / 2)

    def _band(self, way: int, depth: float) -> Box:
        near, far = sorted((self.at, self.at + way * depth))
        if self.across:
            return (self.start, near, self.end, far)
        return (near, self.start, far, self.end)

    def clear(self) -> tuple[Box, ...]:
        """The floor to keep free on both sides so that the way through is usable."""
        swing = self.swing()
        bands = [self._band(1, 0.75), self._band(-1, 0.75)]
        return (*bands, swing) if swing else tuple(bands)


@dataclass(frozen=True)
class Piece:
    """A kind of furniture: its real sizes, and where people put it."""

    sizes: tuple[tuple[float, float], ...]
    """Width along the wall and depth from it, in metres, the usual size first."""

    free: bool = False
    """Whether it stands away from the walls."""

    corner: bool = False
    """Whether it is at home in a corner; otherwise mid-wall."""

    tall: bool = False
    """Whether it would block a window."""

    front: float = 0.6
    """The floor wanted in front of it."""


PIECES: Final[Mapping[str, Piece]] = {
    "bed": Piece(((1.6, 2.0), (1.4, 1.9)), front=0.5),
    "single-bed": Piece(((0.9, 2.0), (0.8, 1.9)), corner=True, front=0.4),
    "wardrobe": Piece(((1.8, 0.6), (1.2, 0.6), (0.8, 0.55)), corner=True, tall=True),
    "desk": Piece(((1.4, 1.2), (1.0, 1.1)), front=0.2),
    "bookcase": Piece(((1.4, 0.32), (0.8, 0.3)), corner=True, tall=True),
    "sofa": Piece(((2.2, 0.9), (1.6, 0.85)), front=0.6),
    "armchair": Piece(((0.85, 0.85), (0.75, 0.75)), corner=True, front=0.4),
    "tv": Piece(((1.5, 0.4), (1.0, 0.35)), front=0.8),
    "fireplace": Piece(((1.4, 0.45), (1.0, 0.4)), tall=True, front=0.8),
    "table": Piece(((1.8, 1.8), (1.2, 1.7), (0.8, 1.6)), free=True),
    "counter": Piece(((3.0, 0.6), (2.4, 0.6), (1.8, 0.6)), corner=True, front=0.9),
    "island": Piece(((1.8, 0.9), (1.2, 0.8)), free=True),
    "fridge": Piece(((0.65, 0.65), (0.6, 0.6)), corner=True, tall=True),
    "washer": Piece(((0.6, 0.6),), corner=True),
    "toilet": Piece(((0.42, 0.68), (0.38, 0.6)), front=0.5),
    "basin": Piece(((0.6, 0.46), (0.45, 0.36)), front=0.5),
    "shower": Piece(((0.9, 0.9), (0.8, 0.8)), corner=True, tall=True, front=0.5),
    "bath": Piece(((1.7, 0.75), (1.5, 0.7)), corner=True, front=0.5),
    "stairs": Piece(((3.0, 0.95), (2.4, 0.85)), corner=True, tall=True, front=0.0),
    "plant": Piece(((0.5, 0.5), (0.4, 0.4)), corner=True, front=0.0),
    "tree": Piece(((1.8, 1.8), (1.2, 1.2)), corner=True, front=0.0),
    "car": Piece(((1.85, 4.3), (1.75, 3.9)), free=True),
}

#: Pieces that like the light: put under a window when one is free.
_LIGHT: Final = frozenset({"desk", "counter", "basin"})


@dataclass(frozen=True)
class Placed:
    """A piece in its place. `back` is the side of the room its back is to."""

    name: str
    box: Box
    back: str
    index: int = 0


@dataclass(frozen=True)
class Plan:
    """A whole floor, worked out, in metres from the house's top left corner."""

    width: float
    depth: float
    cells: tuple[Cell, ...]
    walls: tuple[Stretch, ...]
    """Every wall, whole: `one` and `two` say only whether each side is indoors."""

    edges: tuple[Stretch, ...]
    """Where an outdoor space ends with no wall: a terrace's edge."""

    openings: tuple[Opening, ...]
    areas: Mapping[str, float] = field(default_factory=dict)
    """Each room's area in the document's own unit."""

    def of(self, room: str) -> tuple[Cell, ...]:
        return tuple(cell for cell in self.cells if cell.room == room)


# --------------------------------------------------------------------------
# The arrangement, read
# --------------------------------------------------------------------------

_TOKEN: Final = re.compile(r"\s*(?:([()/])|([^\s()/:]+)(?::([^\s()/]*))?)")


def parse_layout(rows: Sequence[str]) -> Split:
    """The arrangement written as rows of names, top to bottom.

    Names in a row stand side by side. Parentheses hold rows of their own, one
    above another with `/` between: `living (bath / study) garage`. A room that
    comes up twice is one room of several parts, and `name:2` gives a part twice
    the share of its area that a plain `name` gets.

    Raises:
        FloorError: a row does not read as names, parentheses and slashes.
    """
    lines = []
    for index, row in enumerate(rows):
        tokens: list[tuple[str, str]] = []
        position = 0
        text = row.rstrip()
        while position < len(text):
            match = _TOKEN.match(text, position)
            if match is None:
                raise FloorError(
                    f"/layout/{index}", f"{row!r} does not read as room names from {position + 1}."
                )
            mark, name, share = match.groups()
            tokens.append((mark, "") if mark else (name, share if share is not None else "1"))
            position = match.end()
        lines.append(_row(tokens, index, row))
    return Split(across=False, parts=tuple(lines))


def _row(tokens: list[tuple[str, str]], index: int, row: str) -> Slot | Split:
    where = f"/layout/{index}"
    if not tokens:
        raise FloorError(where, "this row names no room.")
    rest = list(reversed(tokens))

    def line(nested: bool) -> Slot | Split:
        parts: list[Slot | Split] = []
        while rest and rest[-1][0] not in (")", "/"):
            name, share = rest.pop()
            if name == "(":
                parts.append(stack())
                continue
            try:
                amount = float(share)
            except ValueError:
                amount = 0.0
            if not 0.0 < amount < 1e6:
                raise FloorError(
                    where,
                    f"'{name}:{share}': after the colon goes this part's share of the room, a "
                    f"number above 0. How big the whole room is, is its `area`.",
                )
            parts.append(Slot(name, amount, index))
        if rest and not nested:
            raise FloorError(
                where,
                f"{row!r} has a {rest[-1][0]!r} outside parentheses. Rooms one above another "
                f"in part of a row go in parentheses, `(bath / study)`; whole rows are "
                f"entries of `layout`.",
            )
        if not parts:
            raise FloorError(where, f"{row!r} has a place with no room in it.")
        return parts[0] if len(parts) == 1 else Split(across=True, parts=tuple(parts))

    depth = 0

    def stack() -> Slot | Split:
        nonlocal depth
        depth += 1
        if depth > NESTED_MOST:
            raise FloorError(where, f"parentheses go at most {NESTED_MOST} deep.")
        lines = [line(nested=True)]
        while rest and rest[-1][0] == "/":
            rest.pop()
            lines.append(line(nested=True))
        if not rest:
            raise FloorError(where, f"{row!r} opens a parenthesis and does not close it.")
        rest.pop()
        depth -= 1
        return lines[0] if len(lines) == 1 else Split(across=False, parts=tuple(lines))

    return line(nested=False)


def slots(node: Slot | Split) -> list[Slot]:
    """Every place in the arrangement, in reading order."""
    if isinstance(node, Slot):
        return [node]
    return [slot for part in node.parts for slot in slots(part)]


# --------------------------------------------------------------------------
# Rooms
# --------------------------------------------------------------------------


def _solve(
    node: Slot | Split, box: Box, sizes: Mapping[Slot, float], cuts: tuple[list[float], list[float]]
) -> list[Cell]:
    """Share `box` out among `node`'s places by area, lining walls up as it goes."""
    if isinstance(node, Slot):
        return [Cell(node.room, box)]
    left, top, right, bottom = box
    areas = [sum(sizes[slot] for slot in slots(part)) for part in node.parts]
    start, end = (left, right) if node.across else (top, bottom)
    seen = cuts[0] if node.across else cuts[1]
    whole = sum(areas)
    edges = [start]
    done = 0.0
    for area in areas[:-1]:
        done += area
        edges.append(start + (end - start) * done / whole)
    edges.append(end)
    for index in range(1, len(edges) - 1):
        near = min(seen, key=lambda cut: abs(cut - edges[index]), default=None)
        if near is None or abs(near - edges[index]) > SNAP:
            continue
        room = min(edges[index] - edges[index - 1], edges[index + 1] - edges[index])
        if abs(near - edges[index]) <= SNAP_SHARE * room:
            edges[index] = near
    seen.extend(edges[1:-1])
    found: list[Cell] = []
    for part, (low, high) in zip(node.parts, pairwise(edges), strict=True):
        inner = (low, top, high, bottom) if node.across else (left, low, right, high)
        found += _solve(part, inner, sizes, cuts)
    return found


def _narrowness(cells: Iterable[Cell]) -> float:
    """How far the rooms are from comfortable proportions, for choosing the house's."""
    cost = 0.0
    for cell in cells:
        left, top, right, bottom = cell.box
        wide, deep = max(right - left, EPSILON), max(bottom - top, EPSILON)
        cost += max(0.0, max(wide / deep, deep / wide) - 1.5) + 4 * max(0.0, 1.3 - min(wide, deep))
    return cost


def _stretches(cells: Sequence[Cell], width: float, depth: float) -> list[Stretch]:
    """Every run of boundary between two different rooms, or a room and the outside."""
    found: list[Stretch] = []
    for cell in cells:
        left, top, right, bottom = cell.box
        if top < EPSILON:
            found.append(Stretch(True, 0.0, left, right, "", cell.room))
        if left < EPSILON:
            found.append(Stretch(False, 0.0, top, bottom, "", cell.room))
        if bottom > depth - EPSILON:
            found.append(Stretch(True, depth, left, right, cell.room, ""))
        if right > width - EPSILON:
            found.append(Stretch(False, width, top, bottom, cell.room, ""))
        for other in cells:
            if other.room == cell.room:
                continue
            x0, y0, x1, y1 = other.box
            if abs(y0 - bottom) < EPSILON and min(right, x1) - max(left, x0) > EPSILON:
                found.append(
                    Stretch(True, bottom, max(left, x0), min(right, x1), cell.room, other.room)
                )
            if abs(x0 - right) < EPSILON and min(bottom, y1) - max(top, y0) > EPSILON:
                found.append(
                    Stretch(False, right, max(top, y0), min(bottom, y1), cell.room, other.room)
                )
    return _joined(found)


def _joined(found: Iterable[Stretch]) -> list[Stretch]:
    """Runs that continue one another, made one."""
    whole: list[Stretch] = []
    for run in sorted(found, key=lambda r: (r.across, r.at, r.one, r.two, r.start)):
        last = whole[-1] if whole else None
        if (
            last is not None
            and (last.across, last.one, last.two) == (run.across, run.one, run.two)
            and abs(last.at - run.at) < EPSILON
            and run.start - last.end < EPSILON
        ):
            whole[-1] = replace(last, end=max(last.end, run.end))
        else:
            whole.append(run)
    return whole


# --------------------------------------------------------------------------
# Doors and windows
# --------------------------------------------------------------------------


def side_of(run: Stretch, room: str) -> str:
    """Which side of `room` this run of its boundary is on."""
    if run.across:
        return "bottom" if run.one == room else "top"
    return "right" if run.one == room else "left"


def _overlap(one: Box, two: Box) -> float:
    wide = min(one[2], two[2]) - max(one[0], two[0])
    deep = min(one[3], two[3]) - max(one[1], two[1])
    return wide * deep if wide > EPSILON and deep > EPSILON else 0.0


def _said(names: Iterable[str]) -> str:
    listed = list(names)
    return ", ".join(listed) if listed else "none"


class _Openings:
    """Places the doors, then the windows, each clear of those before it."""

    def __init__(
        self,
        runs: Sequence[Stretch],
        cells: Sequence[Cell],
        kinds: Mapping[str, str],
        scale: float,
    ) -> None:
        self.runs, self.cells, self.kinds, self.scale = runs, cells, kinds, scale
        self.placed: list[Opening] = []

    def indoors(self, room: str) -> bool:
        return self.kinds.get(room) == "room"

    def thickness(self, run: Stretch) -> float:
        both = self.indoors(run.one) and self.indoors(run.two)
        return INNER_WALL if both else OUTER_WALL

    def free(self, run: Stretch) -> list[tuple[float, float]]:
        """The parts of a run with no opening yet, a jamb in from each end."""
        found = [(run.start + JAMB, run.end - JAMB)]
        for taken in self.placed:
            if taken.across != run.across or abs(taken.at - run.at) > EPSILON:
                continue
            found = [
                part
                for low, high in found
                for part in (
                    (low, min(high, taken.start - JAMB)),
                    (max(low, taken.end + JAMB), high),
                )
                if part[1] - part[0] > EPSILON
            ]
        return found

    def door(self, index: int, door: FloorDoor) -> None:
        where = f"/doors/{index}"
        source = "" if door.source == OUTSIDE else door.source
        target = "" if door.target == OUTSIDE else door.target
        room = target or source
        runs = [run for run in self.runs if {run.one, run.two} == {source, target}]
        beyond = "the outside" if not (source and target) else repr(source)
        if not runs:
            beside = sorted(
                {
                    (run.two if run.one == room else run.one) or OUTSIDE
                    for run in self.runs
                    if room in (run.one, run.two)
                }
            )
            raise FloorError(
                where,
                f"{room!r} and {beyond} share no wall, so no door can join them. {room!r} is "
                f"beside {_said(beside)}: move it in the `layout`, or join it to one of those.",
            )
        if door.side:
            sides = sorted({side_of(run, room) for run in runs})
            runs = [run for run in runs if side_of(run, room) == door.side]
            if not runs:
                raise FloorError(
                    f"{where}/side",
                    f"{room!r} meets {beyond} on its {_said(sides)}, not its {door.side}.",
                )
        if not (self.indoors(source) or self.indoors(target)) and door.type != "open":
            raise FloorError(
                where, "neither side of this door is indoors, so there is no wall for it to be in."
            )
        front = not (self.indoors(source) and self.indoors(target))
        usual, least = DOOR_WIDTHS[door.type]
        if front and door.type == "hinged":
            usual = FRONT_DOOR
        run = max(runs, key=lambda r: max((b - a for a, b in self.free(r)), default=0.0))
        parts = self.free(run)
        room_left = max((high - low for low, high in parts), default=0.0)
        if door.type == "open":
            self.placed.append(self._opening(run, run.start, run.end, door, index, target, True))
            return
        if room_left < least - EPSILON:
            raise FloorError(
                where,
                f"{room!r} and {beyond} share {run.length / self.scale:.1f} of wall with "
                f"{max(room_left, 0.0) / self.scale:.1f} free, and this door needs "
                f"{least / self.scale:.1f}. Give the rooms more area, or arrange them so that "
                f"more of their walls meet.",
            )
        width = min(usual, room_left)
        ways: list[tuple[float, Opening]] = []
        for low, high in parts:
            if high - low < width - EPSILON:
                continue
            for name, start in (
                ("start", low),
                ("end", high - width),
                ("middle", min(max((run.start + run.end - width) / 2, low), high - width)),
            ):
                if door.at and door.at != name:
                    continue
                for hinge_at_start in (True, False):
                    made = self._opening(
                        run, start, start + width, door, index, target or source, hinge_at_start
                    )
                    ways.append((self._cost(made, run, name, front), made))
        self.placed.append(min(ways, key=lambda way: round(way[0], 6))[1])

    def _opening(
        self,
        run: Stretch,
        start: float,
        end: float,
        door: FloorDoor,
        index: int,
        into: str,
        hinge_at_start: bool,
    ) -> Opening:
        return Opening(
            run.across,
            run.at,
            start,
            end,
            door.type,
            self.thickness(run),
            into=1 if run.two == into else -1,
            hinge_at_start=hinge_at_start,
            door=index,
            rooms=(run.one, run.two),
        )

    def _cost(self, made: Opening, run: Stretch, name: str, front: bool) -> float:
        """How awkward a door is: over another's swing, or away from its corner."""
        cost = 0.0
        swing = made.swing()
        for other in self.placed:
            theirs = other.swing()
            if swing and theirs and _overlap(swing, theirs) > 0:
                cost += 10
            cost += 3 * sum(_overlap(box, clear) for box in made.clear() for clear in other.clear())
        central = made.type != "hinged" or front
        if (name == "middle") != central:
            cost += 1
        if made.type == "hinged":
            # The leaf rests against the wall at the corner it is hinged beside.
            near = made.start - run.start if made.hinge_at_start else run.end - made.end
            cost += min(near, 1.0)
            if swing:
                into = [
                    c.box for c in self.cells if c.room == made.rooms[1 if made.into > 0 else 0]
                ]
                inside = sum(_overlap(swing, box) for box in into)
                whole = (swing[2] - swing[0]) * (swing[3] - swing[1])
                cost += 5 * max(0.0, 1 - inside / whole - 0.05)
        return cost

    def windows(self, index: int, room: FloorRoom) -> None:
        """A room's windows, those on one side shared evenly along it."""
        for side in SIDES:
            wanted = [i for i, name in enumerate(room.windows) if name == side]
            if not wanted:
                continue
            where = f"/rooms/{index}/windows/{wanted[0]}"
            outer = [
                run
                for run in self.runs
                if room.id in (run.one, run.two)
                and not self.indoors(run.two if run.one == room.id else run.one)
            ]
            runs = [run for run in outer if side_of(run, room.id) == side]
            if not runs:
                sides = [s for s in SIDES if any(side_of(run, room.id) == s for run in outer)]
                raise FloorError(
                    where,
                    f"{room.id!r} has no outside wall on its {side}, and a window needs one. "
                    f"Its outside walls: {_said(sides)}.",
                )
            parts = [(run, low, high) for run in runs for low, high in self.free(run)]
            count = len(wanted)
            chosen: list[tuple[Stretch, float, float]] = []
            # The longest free part takes the next window, until all are given out.
            given = [0] * len(parts)
            for _ in wanted:
                if parts:
                    take = max(
                        range(len(parts)),
                        key=lambda i: (parts[i][2] - parts[i][1]) / (given[i] + 1),
                    )
                    given[take] += 1
            for (run, low, high), many in zip(parts, given, strict=True):
                zone = (high - low) / many if many else 0.0
                chosen += [(run, low + zone * n, low + zone * (n + 1)) for n in range(many)]
            for run, low, high in chosen:
                width = min(WINDOW_MOST, 0.6 * (high - low))
                if width < WINDOW_LEAST:
                    chosen = []
                    break
                middle = (low + high) / 2
                self.placed.append(
                    Opening(
                        run.across,
                        run.at,
                        middle - width / 2,
                        middle + width / 2,
                        "window",
                        self.thickness(run),
                        rooms=(run.one, run.two),
                    )
                )
            if not chosen:
                raise FloorError(
                    where,
                    f"{room.id!r} has too little free wall on its {side} for "
                    f"{count} window{'s' if count > 1 else ''} beside its doors.",
                )


# --------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------


def work_out(
    rooms: Sequence[FloorRoom],
    doors: Sequence[FloorDoor],
    layout: Sequence[str],
    *,
    across: float = 0.0,
    total: float = 0.0,
    units: str = "m",
) -> Plan:
    """The whole floor from its rooms, its doors and its arrangement.

    Raises:
        FloorError: something does not work out, at the pointer of what to change.
    """
    tree = parse_layout(layout)
    places = slots(tree)
    if len(places) > PLACES_MOST:
        raise FloorError(
            f"/layout/{places[PLACES_MOST].row}",
            f"the layout has {len(places)} places, and at most {PLACES_MOST} are drawn.",
        )
    named = {room.id: room for room in rooms}
    length = FEET if units == "ft" else 1.0
    counted = sum(room.area for room in rooms if room.type == "room")
    factor = total / counted if total and counted else 1.0
    shares: dict[str, float] = {}
    for slot in places:
        if slot.room not in named:
            raise FloorError(
                f"/layout/{slot.row}",
                f"{slot.room!r} is not a room's `id`. The rooms are {_said(named)}.",
            )
        shares[slot.room] = shares.get(slot.room, 0.0) + slot.share
    for index, room in enumerate(rooms):
        if room.id not in shares:
            raise FloorError(
                f"/rooms/{index}/id",
                f"{room.id!r} is in no row of `layout`, so it has no place in the house.",
            )
    # Two places alike (`a a`) are equal, and get equal areas, so a mapping holds.
    sizes = {
        slot: named[slot.room].area * factor * length * length * slot.share / shares[slot.room]
        for slot in places
    }
    for slot in places:
        if sizes[slot] < EPSILON and named[slot.room].area >= EPSILON:
            raise FloorError(
                f"/layout/{slot.row}",
                f"this part of {slot.room!r} has next to none of the room's area. Give it a "
                f"larger share after the colon, or leave the part out.",
            )
        sizes[slot] = max(sizes[slot], EPSILON)
    whole = sum(sizes[slot] for slot in places)
    if whole < ROOM_LEAST**2:
        raise FloorError(
            "/area" if total else "/rooms/0/area",
            "the whole house comes out smaller than a cupboard. An `area` is in square metres, "
            "or in square feet with `units` `ft`.",
        )

    def tiled(wide: float) -> list[Cell]:
        return _solve(tree, (0.0, 0.0, wide, whole / wide), sizes, ([], []))

    if across:
        width = across * length
    else:
        width = min(
            ((whole * share) ** 0.5 for share in PROPORTIONS),
            key=lambda wide: _narrowness(tiled(wide)),
        )
    depth = whole / width
    cells = tiled(width)

    index_of = {room.id: index for index, room in enumerate(rooms)}
    for cell in cells:
        left, top, right, bottom = cell.box
        narrow = min(right - left, bottom - top)
        if narrow < ROOM_LEAST and named[cell.room].type != "void":
            raise FloorError(
                f"/rooms/{index_of[cell.room]}/area",
                f"{cell.room!r} comes out {(right - left) / length:.1f} by "
                f"{(bottom - top) / length:.1f}, too narrow to walk through. Give it more area, "
                f"or a place in the `layout` with less to stretch along.",
            )
    runs = _stretches(cells, width, depth)
    for index, room in enumerate(rooms):
        if not _in_one_piece([cell for cell in cells if cell.room == room.id]):
            raise FloorError(
                f"/rooms/{index}/id",
                f"the parts of {room.id!r} in the `layout` do not touch, so they are not one "
                f"room. Put them side by side or one above the other.",
            )

    kinds = {room.id: room.type for room in rooms}
    openings = _Openings(runs, cells, kinds, length)
    order = sorted(range(len(doors)), key=lambda i: (doors[i].type != "open", not doors[i].at, i))
    for index in order:
        openings.door(index, doors[index])
    for index, room in enumerate(rooms):
        openings.windows(index, room)

    walls: list[Stretch] = []
    edges: list[Stretch] = []
    for run in runs:
        inside = (kinds.get(run.one) == "room", kinds.get(run.two) == "room")
        if any(inside):
            walls.append(replace(run, one="in" if inside[0] else "", two="in" if inside[1] else ""))
        elif "outdoor" in (kinds.get(run.one), kinds.get(run.two)) and not any(
            hole.type == "open"
            and (hole.across, hole.at, hole.start) == (run.across, run.at, run.start)
            for hole in openings.placed
        ):
            edges.append(replace(run, one="", two=""))
    return Plan(
        width=width,
        depth=depth,
        cells=tuple(cells),
        walls=tuple(_walls(walls)),
        edges=tuple(_joined(edges)),
        openings=tuple(openings.placed),
        areas={room.id: room.area * factor for room in rooms},
    )


def _walls(walls: Iterable[Stretch]) -> list[Stretch]:
    """Walls joined end to end by thickness, whichever side is indoors."""
    inner = [run for run in walls if run.one and run.two]
    outer = [replace(run, one="in", two="") for run in walls if not (run.one and run.two)]
    return _joined(inner) + _joined(outer)


def _in_one_piece(cells: Sequence[Cell]) -> bool:
    if len(cells) < 2:
        return True
    reached, waiting = {0}, [0]
    while waiting:
        x0, y0, x1, y1 = cells[waiting.pop()].box
        for index, cell in enumerate(cells):
            a0, b0, a1, b1 = cell.box
            wide, deep = min(x1, a1) - max(x0, a0), min(y1, b1) - max(y0, b0)
            touch = (abs(wide) < EPSILON and deep >= ROOM_LEAST) or (
                abs(deep) < EPSILON and wide >= ROOM_LEAST
            )
            if index not in reached and touch:
                reached.add(index)
                waiting.append(index)
    return len(reached) == len(cells)


# --------------------------------------------------------------------------
# Furniture
# --------------------------------------------------------------------------

#: How many partial arrangements are kept as each piece is added, shared among the
#: pieces: a room with a few is searched widely, and one with eight takes no longer.
_KEPT: Final = 160


@dataclass(frozen=True)
class _Part:
    """One rectangle of a room, inside its walls, and the wall free on each side."""

    box: Box
    wall: tuple[tuple[str, tuple[tuple[float, float], ...]], ...]
    glass: tuple[tuple[str, tuple[tuple[float, float], ...]], ...]


def _parts(plan: Plan, room: str) -> tuple[_Part, ...]:
    """The room's rectangles in from their walls, with what is solid and what is glass."""
    found = []
    for cell in plan.of(room):
        left, top, right, bottom = cell.box
        inset = dict.fromkeys(SIDES, 0.0)
        wall: dict[str, list[tuple[float, float]]] = {side: [] for side in SIDES}
        glass: dict[str, list[tuple[float, float]]] = {side: [] for side in SIDES}
        for run in (*plan.walls, *plan.edges):
            thick = 0.0 if not run.one else INNER_WALL if run.two else OUTER_WALL
            for side, at, low, high in (
                ("top", top, left, right),
                ("bottom", bottom, left, right),
                ("left", left, top, bottom),
                ("right", right, top, bottom),
            ):
                if run.across != (side in ("top", "bottom")) or abs(run.at - at) > EPSILON:
                    continue
                start, end = max(low, run.start), min(high, run.end)
                if end - start < EPSILON:
                    continue
                inset[side] = max(inset[side], thick / 2)
                solid = [(start, end)]
                for hole in plan.openings:
                    if hole.across != run.across or abs(hole.at - at) > EPSILON:
                        continue
                    if hole.type == "window":
                        if hole.end > start and hole.start < end:
                            glass[side].append((hole.start, hole.end))
                        continue
                    solid = [
                        piece
                        for a, b in solid
                        for piece in ((a, min(b, hole.start)), (max(a, hole.end), b))
                        if piece[1] - piece[0] > EPSILON
                    ]
                wall[side] += solid
        box = (
            left + inset["left"],
            top + inset["top"],
            right - inset["right"],
            bottom - inset["bottom"],
        )
        clipped: dict[str, list[tuple[float, float]]] = {}
        for side in SIDES:
            low, high = (box[0], box[2]) if side in ("top", "bottom") else (box[1], box[3])
            joined: list[tuple[float, float]] = []
            for a, b in sorted((max(a, low), min(b, high)) for a, b in wall[side]):
                if joined and a - joined[-1][1] < EPSILON:
                    joined[-1] = (joined[-1][0], max(b, joined[-1][1]))
                elif b - a > EPSILON:
                    joined.append((a, b))
            clipped[side] = joined
        found.append(
            _Part(
                box,
                tuple((side, tuple(clipped[side])) for side in SIDES),
                tuple((side, tuple(glass[side])) for side in SIDES),
            )
        )
    return tuple(found)


def _against(side: str, box: Box, start: float, wide: float, deep: float) -> Box:
    """A piece `wide` along `side` from `start`, reaching `deep` into the room."""
    left, top, right, bottom = box
    if side == "top":
        return (start, top, start + wide, top + deep)
    if side == "bottom":
        return (start, bottom - deep, start + wide, bottom)
    if side == "left":
        return (left, start, left + deep, start + wide)
    return (right - deep, start, right, start + wide)


def _in_front(box: Box, back: str, reach: float) -> Box:
    left, top, right, bottom = box
    if back == "top":
        return (left, bottom, right, bottom + reach)
    if back == "bottom":
        return (left, top - reach, right, top)
    if back == "left":
        return (right, top, right + reach, bottom)
    return (left - reach, top, left, bottom)


def _middle(box: Box) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


@lru_cache(maxsize=512)
def _arrangements(
    parts: tuple[_Part, ...], clear: tuple[Box, ...], wanted: tuple[tuple[str, str], ...]
) -> tuple[tuple[float, tuple[Placed, ...]], ...]:
    """The best ways to place every piece, cheapest first; empty when there is none."""
    # The largest pieces choose first, and a television looks for its sofa.
    order = sorted(
        range(len(wanted)),
        key=lambda i: (
            wanted[i][0] == "tv",
            wanted[i][0] == "plant",
            -PIECES[wanted[i][0]].sizes[0][0] * PIECES[wanted[i][0]].sizes[0][1],
            i,
        ),
    )
    states: list[tuple[float, tuple[Placed, ...]]] = [(0.0, ())]
    for index in order:
        deadline.check()
        name, side = wanted[index]
        grown: list[tuple[float, tuple[Placed, ...]]] = []
        for cost, placed in states:
            for more, box, back in _candidates(parts, clear, name, side, placed):
                grown.append((cost + more, (*placed, Placed(name, box, back, index))))
        grown.sort(key=lambda state: round(state[0], 6))
        states = grown[: _KEPT // len(wanted)]
    return tuple(states)


def _candidates(
    parts: tuple[_Part, ...],
    clear: tuple[Box, ...],
    name: str,
    wanted: str,
    placed: tuple[Placed, ...],
) -> Iterable[tuple[float, Box, str]]:
    piece = PIECES[name]
    taken = [one.box for one in placed]
    for smaller, (wide, deep) in enumerate(piece.sizes):
        for part in parts:
            if piece.free:
                found = _standing(part, wide, deep, name, placed)
            else:
                found = _leaning(part, wide, deep, name, piece, placed)
            for cost, box, back in found:
                if wanted and back != wanted:
                    continue
                if any(_overlap(box, other) for other in (*taken, *clear)):
                    continue
                for one in placed:
                    ahead = _in_front(one.box, one.back, PIECES[one.name].front)
                    if one.back and _overlap(box, ahead):
                        cost += 2.0
                if back and piece.front:
                    ahead = _in_front(box, back, piece.front)
                    whole = (ahead[2] - ahead[0]) * (ahead[3] - ahead[1])
                    inside = sum(_overlap(ahead, each.box) for each in parts)
                    cost += 3.0 * max(0.0, 1 - inside / whole)
                    cost += sum(1.0 for other in taken if _overlap(ahead, other))
                yield cost + 0.8 * smaller, box, back


def _standing(
    part: _Part, wide: float, deep: float, name: str, placed: tuple[Placed, ...]
) -> Iterable[tuple[float, Box, str]]:
    """Places for a piece that stands clear of the walls: the middle, or near it."""
    left, top, right, bottom = part.box
    for w, d, back in ((wide, deep, "top"), (deep, wide, "left")):
        room_x, room_y = right - left - w, bottom - top - d
        if room_x < 0.1 or room_y < 0.1:
            continue
        for i in range(7):
            for j in range(7):
                x, y = left + 0.05 + (room_x - 0.1) * i / 6, top + 0.05 + (room_y - 0.1) * j / 6
                box = (x, y, x + w, y + d)
                off = (abs(i - 3) + abs(j - 3)) / 6
                if name == "island":
                    counters = [one for one in placed if one.name == "counter"]
                    if counters:
                        ahead = _in_front(counters[0].box, counters[0].back, 0.95)
                        near = _overlap(_in_front(ahead, counters[0].back, 0.3), box)
                        off = 1.0 - min(1.0, near / (0.3 * wide))
                        if (counters[0].back in ("top", "bottom")) != (back == "top"):
                            off += 1
                yield off, box, back


def _leaning(
    part: _Part,
    wide: float,
    deep: float,
    name: str,
    piece: Piece,
    placed: tuple[Placed, ...],
) -> Iterable[tuple[float, Box, str]]:
    """Places against a wall: its ends, its middle, and flush beside another piece."""
    glass = dict(part.glass)
    left, top, right, bottom = part.box
    for side, walls in part.wall:
        across = side in ("top", "bottom")
        if deep > (bottom - top if across else right - left) + EPSILON:
            continue
        corners = (left, right) if across else (top, bottom)
        for low, high in walls:
            if high - low < wide - EPSILON:
                continue
            starts = {low: False, high - wide: False}
            for one in placed:
                span = (one.box[0], one.box[2]) if across else (one.box[1], one.box[3])
                for start in (span[1], span[0] - wide):
                    if low - EPSILON <= start <= high - wide + EPSILON:
                        starts.setdefault(start, True)
            middles = [(low + high - wide) / 2, (corners[0] + corners[1] - wide) / 2]
            middles += [(a + b - wide) / 2 for a, b in glass[side]]
            for start in middles:
                if low - EPSILON <= start <= high - wide + EPSILON:
                    starts.setdefault(start, False)
            for start in sorted(starts):
                box = _against(side, part.box, start, wide, deep)
                gap = min(start - corners[0], corners[1] - start - wide)
                if piece.corner:
                    cost = min(1.0, max(0.0, gap)) * 0.8
                else:
                    off = abs(start + wide / 2 - (corners[0] + corners[1]) / 2)
                    cost = min(1.0, off / (corners[1] - corners[0])) * 1.2
                lit = sum(max(0.0, min(b, start + wide) - max(a, start)) for a, b in glass[side])
                if piece.tall and lit > EPSILON:
                    cost += 4.0
                elif name in _LIGHT and lit > 0.3:
                    cost -= 0.7
                yield cost + _company(name, box, side, placed), box, side


def _company(name: str, box: Box, back: str, placed: tuple[Placed, ...]) -> float:
    """What a piece wants of the others: a television its sofa, a fridge its counter."""
    cost = 0.0
    x, y = _middle(box)
    for one in placed:
        ox, oy = _middle(one.box)
        if name == "tv" and one.name in ("sofa", "bed"):
            if back != OPPOSITE[one.back]:
                cost += 1.5
            cost += min(1.5, abs(x - ox) if back in ("top", "bottom") else abs(y - oy))
        if {name, one.name} in ({"fridge", "counter"}, {"washer", "counter"}):
            apart = max(
                box[0] - one.box[2], one.box[0] - box[2], box[1] - one.box[3], one.box[1] - box[3]
            )
            cost += 0.0 if apart < 0.02 else 0.8
        if name == "armchair" and one.name == "sofa" and back == one.back:
            cost += 0.3
    return cost


def split_piece(entry: str) -> tuple[str, str]:
    """A `furniture` entry's piece and, when it says, the side it goes against."""
    name, _, side = entry.strip().partition(" ")
    return name, side.strip()


def arrangements(plan: Plan, room: FloorRoom) -> tuple[tuple[float, tuple[Placed, ...]], ...]:
    """The best ways to furnish `room`, cheapest first; empty when nothing fits."""
    if not room.furniture:
        return ((0.0, ()),)
    clear = tuple(
        box
        for hole in plan.openings
        if room.id in hole.rooms and hole.type not in ("window", "open")
        for box in hole.clear()
    )
    return _arrangements(
        _parts(plan, room.id), clear, tuple(split_piece(entry) for entry in room.furniture)
    )


def inside(plan: Plan, room: str) -> tuple[Box, ...]:
    """The room's floor, in from its walls: a rectangle per part."""
    return tuple(part.box for part in _parts(plan, room))


def floor(plan: Plan, room: str) -> tuple[Box, ...]:
    """The room's whole floor as it is seen, its parts joined where they meet."""
    cells, parts = plan.of(room), inside(plan, room)
    joins: list[Box] = []
    for one, (a, near) in enumerate(zip(cells, parts, strict=True)):
        for b, far in zip(cells[one + 1 :], parts[one + 1 :], strict=True):
            for (c, low), (d, high) in (((a, near), (b, far)), ((b, far), (a, near))):
                if abs(c.box[3] - d.box[1]) < EPSILON:
                    joins.append((max(low[0], high[0]), low[3], min(low[2], high[2]), high[1]))
                if abs(c.box[2] - d.box[0]) < EPSILON:
                    joins.append((low[2], max(low[1], high[1]), high[0], min(low[3], high[3])))
    wide = EPSILON
    return (*parts, *(j for j in joins if j[2] - j[0] > wide and j[3] - j[1] > wide))


def check_furniture(plan: Plan, rooms: Sequence[FloorRoom]) -> None:
    """Refuse a room whose pieces cannot all stand in it.

    Raises:
        FloorError: at the first piece there is no place for.
    """
    for index, room in enumerate(rooms):
        if arrangements(plan, room):
            continue
        fitted = 0
        while arrangements(plan, replace(room, furniture=room.furniture[: fitted + 1])):
            fitted += 1
        raise FloorError(
            f"/rooms/{index}/furniture/{fitted}",
            f"there is no place in {room.id!r} for {room.furniture[fitted]!r} clear of its doors"
            + (f" and of {_said(room.furniture[:fitted])}" if fitted else "")
            + ". Give the room more area, move a door with `at`, or leave the piece out.",
        )


__all__ = [
    "DOOR_WIDTHS",
    "OUTSIDE",
    "PIECES",
    "SIDES",
    "Cell",
    "FloorDoor",
    "FloorError",
    "FloorRoom",
    "Opening",
    "Placed",
    "Plan",
    "Stretch",
    "arrangements",
    "check_furniture",
    "floor",
    "inside",
    "parse_layout",
    "slots",
    "split_piece",
    "work_out",
]
