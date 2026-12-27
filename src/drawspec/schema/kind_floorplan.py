"""The `floorplan` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

from collections.abc import Mapping
from difflib import get_close_matches
from typing import Any, Final

from drawspec import floors
from drawspec.schema._checks import _listed, _optional_number, _pointer
from drawspec.schema._constants import (
    FLOORPLAN_FURNITURE_MAX,
    FLOORPLAN_ROW_MAX,
    FLOORPLAN_WINDOW_MAX,
)
from drawspec.schema._model import Document, Violation

_PLACED = (
    "nothing in a floor plan is placed by coordinates: `layout` says which rooms are beside "
    "which, and `area` how big each is"
)
_SIZED = "a room's size is its `area`; its width and depth follow from the `layout`"
_OPENS = "a door swings into its `to` room, hinged at the nearest corner; swap `from` and `to`"

#: Why a floor plan has no place for a field an author may reach for.
FLOORPLAN_REFUSED: Final = {
    "x": _PLACED,
    "y": _PLACED,
    "position": _PLACED,
    "size": _SIZED,
    "depth": _SIZED,
    "length": _SIZED,
    "dimensions": (
        "the sizes are approximate, so no measured lines are drawn: `areas` writes each room's "
        "area under its name"
    ),
    "walls": "the walls follow from the rooms: one round the house, one between two rooms",
    "nodes": "a floor plan's spaces are its `rooms`",
    "edges": "a way between two rooms is a `doors` entry",
    "floors": "one drawing is one floor: write a document per floor",
    "storeys": "one drawing is one floor: write a document per floor",
    "items": "what stands in a room is its `furniture`",
    "doors": "a door joins two rooms, so `doors` is the document's, beside `rooms`",
    "swing": _OPENS,
    "hinge": _OPENS,
    "between": "a door goes `from` one room `to` the room it opens into",
    "label": "a room's name is `text`",
    "name": "a room's name is `text`",
}


def _floorplan_refusal(violation: Violation) -> Violation:
    """A structural refusal on a floor plan, told what this kind means by it."""
    name = violation.pointer.split("/")[-1]
    unknown = "is not" in violation.message and "field" in violation.message
    if name in FLOORPLAN_REFUSED and unknown:
        return Violation(violation.pointer, f"{name!r}: {FLOORPLAN_REFUSED[name]}.")
    return violation


def _furniture_problem(entry: Any) -> str | None:
    """Why `entry` is not a piece of furniture, or None when it is one."""
    if not isinstance(entry, str):
        return None  # The structural check has already said so.
    name, side = floors.split_piece(entry)
    if name not in floors.PIECES:
        near = get_close_matches(entry.strip().replace(" ", "-"), floors.PIECES, n=1)
        near = near or get_close_matches(name, floors.PIECES, n=1)
        hint = f" Did you mean `{near[0]}`?" if near else ""
        return (
            f"{entry!r} is not a piece this kind draws.{hint} The pieces are "
            f"{', '.join(floors.PIECES)}; anything else can be said in the room's `text`."
        )
    if side and side not in floors.SIDES:
        return (
            f"{entry!r}: after the piece goes the side of the room it stands against — "
            f"{', '.join(floors.SIDES)} — or nothing, and a place is found for it."
        )
    if side and floors.PIECES[name].free:
        return f"a {name} stands clear of the walls, so it takes no side: write `{name}`."
    return None


def _floorplan_violations(document: Mapping[str, Any]) -> list[Violation]:
    """Every name known and every size real, then the whole floor worked out once."""
    found: list[Violation] = []
    rows = _listed(document, "layout")
    if len(rows) > FLOORPLAN_ROW_MAX:
        found.append(
            Violation(
                _pointer("layout", FLOORPLAN_ROW_MAX),
                f"at most {FLOORPLAN_ROW_MAX} rows: rooms one above another in part of the "
                f"house go in parentheses, `living (bath / study)`.",
            )
        )
    rooms = _listed(document, "rooms")
    known: set[str] = set()
    for index, room in enumerate(rooms):
        if not isinstance(room, dict):
            continue
        here = _pointer("rooms", index)
        name = room.get("id")
        if isinstance(name, str):
            if name == floors.OUTSIDE:
                found.append(
                    Violation(
                        f"{here}/id",
                        "`outside` is what a `doors` entry calls the world beyond the walls. "
                        "Give the room another `id`.",
                    )
                )
            elif name.split() != [name] or any(mark in name for mark in "()/:"):
                found.append(Violation(f"{here}/id", _ID_ADVICE.format(name=name)))
            elif name in known:
                found.append(
                    Violation(
                        f"{here}/id",
                        f"{name!r} is already a room. One room of several parts is one entry "
                        f"here, named twice in the `layout`.",
                    )
                )
            known.add(name)
        bare = room.get("type") == "void"
        for field, most in (
            ("windows", FLOORPLAN_WINDOW_MAX),
            ("furniture", FLOORPLAN_FURNITURE_MAX),
        ):
            entries = room.get(field)
            if not isinstance(entries, list) or not entries:
                continue
            if bare or (field == "windows" and room.get("type") == "outdoor"):
                found.append(
                    Violation(
                        f"{here}/{field}",
                        f"a room of type {room['type']!r} has no {field}: only what is "
                        f"{'there' if bare else 'indoors'} can have them.",
                    )
                )
            if len(entries) > most:
                found.append(
                    Violation(
                        f"{here}/{field}/{most}",
                        f"at most {most} {field} to a room: past that its name has no room left.",
                    )
                )
            for place, entry in enumerate(entries):
                problem = None
                if field == "furniture":
                    problem = _furniture_problem(entry)
                elif isinstance(entry, str) and entry not in floors.SIDES:
                    problem = (
                        f"{entry!r} is not a side of a room: a window is on its "
                        f"{', '.join(floors.SIDES)}, as the plan lies on the page."
                    )
                if problem:
                    found.append(Violation(f"{here}/{field}/{place}", problem))
        if bare and room.get("text"):
            found.append(
                Violation(f"{here}/text", "a `void` is not part of the house, so it has no name.")
            )
    for index, door in enumerate(_listed(document, "doors")):
        if not isinstance(door, dict):
            continue
        here = _pointer("doors", index)
        for end in ("from", "to"):
            name = door.get(end)
            if isinstance(name, str) and name != floors.OUTSIDE and name not in known:
                found.append(
                    Violation(
                        f"{here}/{end}",
                        f"{name!r} is not a room's `id`, nor `outside`. The rooms are "
                        f"{', '.join(sorted(known))}.",
                    )
                )
        if door.get("from") == door.get("to") and isinstance(door.get("from"), str):
            found.append(Violation(here, "a door joins two rooms, and this one names one twice."))
        if door.get("type") == "open" and "at" in door:
            found.append(
                Violation(
                    here,
                    "an `open` way has no wall at all, so it has no place along it. A "
                    "gap in a wall is an `arch`.",
                )
            )
    if found or not rooms:
        return found
    try:
        parsed = _floorplan_document(document)
        plan = floors.work_out(
            parsed.floor_rooms,
            parsed.floor_doors,
            parsed.floor_layout,
            across=parsed.floor_across,
            total=parsed.floor_area,
            units=parsed.floor_units,
        )
        floors.check_furniture(plan, parsed.floor_rooms)
    except floors.FloorError as error:
        return [Violation(error.pointer, error.message)]
    except (ArithmeticError, KeyError, TypeError, ValueError):
        return []  # The structural check has already said what is malformed.
    return []


_ID_ADVICE: Final = (
    "{name!r} cannot be written in a `layout`, where spaces, `(`, `)`, `/` and `:` mean "
    "something. Use one word, `bed-2`; the words on the plan are the room's `text`."
)


def _floorplan_document(document: Mapping[str, Any]) -> Document:
    """A floor: its rooms, how they are arranged, and the ways between them."""
    return Document(
        kind=str(document["kind"]),
        title=str(document.get("title", "")),
        description=str(document.get("description", "")),
        caption=str(document.get("caption", "")),
        width=_optional_number(document.get("width")),
        height=_optional_number(document.get("height")),
        height_binding=bool(document.get("height_binding", False)),
        theme=str(document.get("theme", "")),
        floor_layout=tuple(str(row) for row in document["layout"]),
        floor_rooms=tuple(
            floors.FloorRoom(
                id=str(room["id"]),
                area=float(room["area"]),
                text=str(room.get("text", "")),
                type=str(room.get("type", "room")),
                windows=tuple(str(side) for side in room.get("windows", ())),
                furniture=tuple(str(piece) for piece in room.get("furniture", ())),
                role=str(room.get("role", "step")),
            )
            for room in document["rooms"]
        ),
        floor_doors=tuple(
            floors.FloorDoor(
                source=str(door["from"]),
                target=str(door["to"]),
                type=str(door.get("type", "hinged")),
                side=str(door.get("side", "")),
                at=str(door.get("at", "")),
            )
            for door in document.get("doors", ())
        ),
        floor_across=float(document.get("across", 0.0)),
        floor_area=float(document.get("area", 0.0)),
        floor_units=str(document.get("units", "m")),
        floor_areas=bool(document.get("areas", False)),
        floor_north=str(document.get("north", "")),
    )
