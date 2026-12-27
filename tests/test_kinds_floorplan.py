"""`floorplan` — a house's rooms, with nothing placed by coordinates.

What is promised: the rooms fill the house and keep their areas, a door is on the
wall its rooms share, furniture stands clear of doors and of the room's name, and
whatever does not work out is refused where it is written.
"""

from __future__ import annotations

import copy
import json
import re
from itertools import combinations
from pathlib import Path
from typing import Any

import pytest

from drawspec import render
from drawspec.errors import FitError
from drawspec.floors import (
    OPPOSITE,
    PIECES,
    ROOM_LEAST,
    Cell,
    FloorDoor,
    FloorError,
    FloorRoom,
    Plan,
    arrangements,
    parse_layout,
    slots,
    work_out,
)
from drawspec.kinds.floorplan import _GLYPHS, FloorplanDrawing, floorplan_drawing
from drawspec.render import fit
from drawspec.scene import extents
from drawspec.schema import (
    FLOORPLAN_DOOR_MAX,
    FLOORPLAN_DOOR_TYPES,
    FLOORPLAN_REFUSED,
    FLOORPLAN_ROOM_MAX,
    FLOORPLAN_SIDES,
    READABILITY_BUDGET,
    parse_document,
    validate_document,
)
from drawspec.text.measure import TextMeasurer
from drawspec.theme import load_theme

REFERENCES = sorted((Path(__file__).parents[1] / "docs/reference").glob("floorplan-*.json"))
THEME = load_theme()
MEASURER = TextMeasurer()

HOUSE: dict[str, Any] = {
    "version": 1,
    "kind": "floorplan",
    "layout": ["living kitchen", "bed hall bath"],
    "rooms": [
        {"id": "living", "text": "Living room", "area": 22},
        {"id": "kitchen", "text": "Kitchen", "area": 12},
        {"id": "bed", "text": "Bedroom", "area": 14},
        {"id": "hall", "text": "Hall", "area": 8},
        {"id": "bath", "text": "Bath", "area": 6},
    ],
}


def house(**extra: Any) -> dict[str, Any]:
    return copy.deepcopy(HOUSE) | extra


def with_room(index: int, **fields: Any) -> dict[str, Any]:
    document = house()
    document["rooms"][index] |= fields
    return document


def pointers(document: dict[str, Any]) -> list[str]:
    return [violation.pointer for violation in validate_document(document)]


def messages(document: dict[str, Any]) -> str:
    return "\n".join(violation.message for violation in validate_document(document))


def drawn(document: dict[str, Any]) -> FloorplanDrawing:
    assert validate_document(document) == ()
    parsed = parse_document(document)
    return fit(THEME, lambda scaled: floorplan_drawing(parsed, scaled, MEASURER)).value


def size(cell: Cell) -> float:
    left, top, right, bottom = cell.box
    return (right - left) * (bottom - top)


def apart(one: tuple[float, ...], two: tuple[float, ...]) -> bool:
    close = 1e-6
    return (
        one[2] <= two[0] + close
        or two[2] <= one[0] + close
        or one[3] <= two[1] + close
        or two[3] <= one[1] + close
    )


def load(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


# --------------------------------------------------------------------------
# The references
# --------------------------------------------------------------------------


def test_there_are_at_least_three_references() -> None:
    assert len(REFERENCES) >= 3


@pytest.mark.parametrize("path", REFERENCES, ids=lambda path: path.stem)
def test_furniture_is_clear_of_the_names_the_doors_and_itself(path: Path) -> None:
    drawing = drawn(load(path))
    for pieces in drawing.furniture:
        for one, two in combinations(pieces, 2):
            assert apart(one.box, two.box), (one, two)
        for piece in pieces:
            for hole in drawing.plan.openings:
                swing = hole.swing()
                assert swing is None or apart(piece.box, swing), (piece, hole)
    for one_name, two_name in combinations(drawing.names, 2):
        assert apart(one_name, two_name)


@pytest.mark.parametrize("path", REFERENCES, ids=lambda path: path.stem)
def test_a_reference_draws_the_same_twice(path: Path) -> None:
    assert render(load(path)) == render(load(path))


# --------------------------------------------------------------------------
# The arrangement
# --------------------------------------------------------------------------


def test_a_layout_reads_rows_stacks_and_shares() -> None:
    tree = parse_layout(["a b", "c (d / e:2 (f/g)) h"])
    assert [slot.room for slot in slots(tree)] == list("abcdefgh")
    assert [slot.share for slot in slots(tree)] == [1, 1, 1, 1, 2, 1, 1, 1]
    assert [slot.row for slot in slots(tree)] == [0, 0, 1, 1, 1, 1, 1, 1]


@pytest.mark.parametrize(
    "row", ["", "a / b", "a )", "(a / b", "(a / )", "()", "a:0", "a:x", "a:", "a:nan", ": a"]
)
def test_a_row_that_does_not_read_is_refused_at_its_row(row: str) -> None:
    with pytest.raises(FloorError) as caught:
        parse_layout(["a", row])
    assert caught.value.pointer == "/layout/1"


def plan_of(document: dict[str, Any]) -> Plan:
    return drawn(document).plan


def test_the_rooms_fill_the_house_and_nothing_overlaps() -> None:
    plan = plan_of(house())
    assert sum(size(cell) for cell in plan.cells) == pytest.approx(plan.width * plan.depth)
    for one, two in combinations(plan.cells, 2):
        assert apart(one.box, two.box)


def test_a_room_is_about_as_big_as_it_says() -> None:
    plan = plan_of(house())
    for room in HOUSE["rooms"]:
        found = sum(size(cell) for cell in plan.of(room["id"]))
        assert found == pytest.approx(room["area"], rel=0.2)


def test_rooms_lie_as_the_layout_does() -> None:
    plan = plan_of(house())
    (living,), (kitchen,), (bed,), (bath,) = (
        plan.of(name) for name in ("living", "kitchen", "bed", "bath")
    )
    assert living.box[2] == kitchen.box[0]
    assert living.box[3] == bed.box[1]
    assert bed.box[2] < bath.box[0]


def test_walls_that_nearly_line_up_are_lined_up() -> None:
    rooms = [FloorRoom("a", 12), FloorRoom("b", 12), FloorRoom("c", 12.4), FloorRoom("d", 11.6)]
    plan = work_out(rooms, [], ["a b", "c d"])
    assert plan.of("a")[0].box[2] == plan.of("c")[0].box[2]


def test_percentages_of_a_total_are_the_same_house_as_areas() -> None:
    shares = house(area=62)
    for room in shares["rooms"]:
        room["area"] *= 100 / 62
    one, two = plan_of(house()), plan_of(shares)
    assert one.width == pytest.approx(two.width)
    assert two.areas["living"] == pytest.approx(22)


def test_square_feet_are_the_same_house_as_square_metres() -> None:
    feet = house(units="ft")
    for room in feet["rooms"]:
        room["area"] /= 0.3048**2
    assert plan_of(feet).width == pytest.approx(plan_of(house()).width)


def test_across_is_how_wide_the_house_is() -> None:
    assert plan_of(house(across=9)).width == 9


def test_a_room_named_twice_is_one_room_with_no_wall_inside() -> None:
    document = house(layout=["living kitchen", "living:2 bed hall bath"])
    plan = plan_of(document)
    upper, lower = plan.of("living")
    assert upper.box[3] == lower.box[1]
    shared = min(upper.box[2], lower.box[2])
    for wall in plan.walls:
        if wall.across and wall.at == upper.box[3]:
            assert wall.start >= shared - 1e-6


def test_parts_that_do_not_touch_are_refused() -> None:
    assert pointers(house(layout=["living kitchen", "bed hall", "bath living"])) == ["/rooms/0/id"]


def test_a_void_leaves_the_house_not_a_rectangle() -> None:
    document = house(layout=["living kitchen", "bed hall bath yard"])
    document["rooms"].append({"id": "yard", "type": "void", "area": 8})
    plan = plan_of(document)
    yard = plan.of("yard")[0].box
    assert not any(wall.at == plan.depth and wall.end > yard[0] + 0.1 for wall in plan.walls)


# --------------------------------------------------------------------------
# Doors and windows
# --------------------------------------------------------------------------


@pytest.mark.parametrize("kind", FLOORPLAN_DOOR_TYPES)
def test_a_door_is_on_the_wall_its_rooms_share(kind: str) -> None:
    ends = ("outside", "living") if kind == "garage" else ("living", "bed")
    plan = plan_of(house(doors=[{"from": ends[0], "to": ends[1], "type": kind}]))
    (hole,) = plan.openings
    assert {name for name in hole.rooms if name} == set(ends) - {"outside"}
    left, top, right, bottom = plan.of("living")[0].box
    assert hole.at in ((top, bottom) if hole.across else (left, right))


def test_a_door_opens_into_its_to_room() -> None:
    down = plan_of(house(doors=[{"from": "living", "to": "bed"}])).openings[0]
    up = plan_of(house(doors=[{"from": "bed", "to": "living"}])).openings[0]
    assert (down.into, up.into) == (1, -1)


def test_doors_do_not_swing_into_each_other() -> None:
    doors = [{"from": "hall", "to": name} for name in ("living", "bed", "bath")]
    doors.append({"from": "outside", "to": "hall"})
    swings = [hole.swing() for hole in plan_of(house(doors=doors)).openings]
    for one, two in combinations([swing for swing in swings if swing], 2):
        assert apart(one, two)


def test_at_and_side_overrule_the_place() -> None:
    door = {"from": "outside", "to": "living", "side": "left", "at": "end"}
    plan = plan_of(house(doors=[door]))
    (hole,) = plan.openings
    assert (hole.across, hole.at) == (False, 0.0)
    assert hole.end == pytest.approx(plan.of("living")[0].box[3], abs=0.2)


def test_a_door_between_rooms_apart_is_refused_naming_the_neighbours() -> None:
    document = house(doors=[{"from": "living", "to": "bath"}])
    assert pointers(document) == ["/doors/0"]
    assert "share no wall" in messages(document)
    assert "kitchen" in messages(document)


def test_a_door_on_a_side_the_rooms_do_not_meet_on_is_refused() -> None:
    document = house(doors=[{"from": "outside", "to": "living", "side": "right"}])
    assert pointers(document) == ["/doors/0/side"]
    assert "left, top" in messages(document)


def test_a_door_with_too_little_wall_is_refused() -> None:
    document = house(layout=["living kitchen", "bed hall bath"], across=16)
    document["doors"] = [{"from": "outside", "to": "bath", "type": "garage", "side": "right"}]
    assert pointers(document) == ["/doors/0"]
    assert "this door needs 2.0" in messages(document)


def test_two_windows_on_a_side_share_it_and_miss_the_door() -> None:
    document = with_room(0, windows=["top", "top", "left"])
    document["doors"] = [{"from": "outside", "to": "living", "side": "top"}]
    holes = [hole for hole in plan_of(document).openings if hole.across]
    assert sorted(hole.type for hole in holes) == ["hinged", "window", "window"]
    for one, two in combinations(holes, 2):
        assert one.end < two.start or two.end < one.start


def test_a_window_needs_an_outside_wall() -> None:
    document = with_room(0, windows=["left", "bottom"])
    assert pointers(document) == ["/rooms/0/windows/1"]
    assert "Its outside walls: top, left" in messages(document)


# --------------------------------------------------------------------------
# Furniture
# --------------------------------------------------------------------------


def test_every_piece_is_drawn_described_and_fits_a_big_room() -> None:
    assert set(_GLYPHS) == set(PIECES)
    schema = (Path(__file__).parents[1] / "schema/drawspec-v1.schema.json").read_text("utf-8")
    for name in PIECES:
        assert f"`{name}`" in schema
        drawing = drawn(with_room(0, area=60, furniture=[name]))
        (piece,) = drawing.furniture[0]
        assert piece.name == name


@pytest.mark.parametrize("side", FLOORPLAN_SIDES)
def test_a_side_puts_a_piece_against_that_wall(side: str) -> None:
    (piece,) = drawn(with_room(0, furniture=[f"sofa {side}"])).furniture[0]
    assert piece.back == side


def test_a_television_faces_the_sofa() -> None:
    sofa, tv = sorted(
        drawn(with_room(0, furniture=["tv", "sofa"])).furniture[0], key=lambda piece: piece.name
    )
    assert tv.back == OPPOSITE[sofa.back]


def test_a_tall_piece_does_not_stand_in_a_window() -> None:
    drawing = drawn(with_room(0, windows=["top", "left"], furniture=["wardrobe", "bookcase"]))
    for piece in drawing.furniture[0]:
        for hole in drawing.plan.openings:
            if hole.across != (piece.back in ("top", "bottom")) or piece.back not in (
                "top",
                "left",
            ):
                continue
            low, high = (0, 2) if hole.across else (1, 3)
            assert piece.box[high] <= hole.start + 1e-6 or piece.box[low] >= hole.end - 1e-6


def test_a_piece_with_nowhere_to_stand_is_refused_by_name() -> None:
    document = with_room(4, furniture=["basin", "car"])
    assert pointers(document) == ["/rooms/4/furniture/1"]
    assert "'car'" in messages(document)


def test_no_furniture_is_one_empty_arrangement() -> None:
    plan = work_out([FloorRoom("a", 12)], [FloorDoor("outside", "a")], ["a"])
    assert arrangements(plan, FloorRoom("a", 12)) == ((0.0, ()),)


def test_an_unknown_piece_is_refused_with_the_nearest() -> None:
    document = with_room(0, furniture=["sofa", "book case", "couch", "bed north", "table left"])
    assert pointers(document) == [f"/rooms/0/furniture/{index}" for index in (1, 2, 3, 4)]
    assert "`bookcase`" in messages(document)


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("document", "pointer"),
    [
        (house(layout=["living kitchen", "bed hall bath attic"]), "/layout/1"),
        (house(layout=["living kitchen", "bed hall"]), "/rooms/4/id"),
        (house(layout=["living"] * 9), "/layout/8"),
        (house(layout=["(" * 500]), "/layout/0"),
        (house(layout=["living " * 60]), "/layout/0"),
        (house(area=1e-3), "/area"),
        (house(layout=["living (kitchen:5e-324 / bed)", "kitchen:1000 hall bath"]), "/layout/0"),
        (house(across=1e6), "/rooms/0/area"),
        (with_room(0, id="living room"), "/rooms/0/id"),
        (with_room(0, id="outside"), "/rooms/0/id"),
        (with_room(1, id="living"), "/rooms/1/id"),
        (with_room(3, area=0.5), "/rooms/3/area"),
        (with_room(0, windows=["north"]), "/rooms/0/windows/0"),
        (with_room(0, windows=["top"] * 7), "/rooms/0/windows/6"),
        (with_room(0, furniture=["plant"] * 9), "/rooms/0/furniture/8"),
        (with_room(4, type="outdoor", windows=["right"]), "/rooms/4/windows"),
        (with_room(4, type="void", furniture=["bed"], text=""), "/rooms/4/furniture"),
        (with_room(4, type="void"), "/rooms/4/text"),
        (house(doors=[{"from": "attic", "to": "hall"}]), "/doors/0/from"),
        (house(doors=[{"from": "hall", "to": "hall"}]), "/doors/0"),
        (house(doors=[{"from": "hall", "to": "bed", "type": "open", "at": "end"}]), "/doors/0"),
    ],
)
def test_a_plan_that_does_not_work_out_is_refused_where_it_is_written(
    document: dict[str, Any], pointer: str
) -> None:
    assert pointers(document) == [pointer]


@pytest.mark.parametrize("name", ["x", "size", "name", "dimensions", "items", "doors"])
def test_a_field_an_author_reaches_for_says_what_to_write(name: str) -> None:
    document = with_room(0, **{name: 3})
    assert pointers(document) == [f"/rooms/0/{name}"]
    assert FLOORPLAN_REFUSED[name] in messages(document)


def test_a_room_no_wider_than_a_shelf_says_how_wide_it_came_out() -> None:
    plan_rooms = [FloorRoom("a", 40), FloorRoom("b", 3)]
    with pytest.raises(FloorError, match="too narrow to walk through"):
        work_out(plan_rooms, [], ["a", "b"])
    assert ROOM_LEAST == 0.8


def test_the_budget_is_the_declared_one() -> None:
    assert dict(READABILITY_BUDGET["floorplan"]) == {
        "rooms": FLOORPLAN_ROOM_MAX,
        "doors": FLOORPLAN_DOOR_MAX,
    }


def test_a_name_with_no_room_beside_the_furniture_is_a_fit_error() -> None:
    pieces = ["shower", "bath", "toilet", "basin"]
    document = with_room(4, text="Bath\n" * 9 + "Bath", furniture=pieces)
    assert validate_document(document) == ()
    with pytest.raises(FitError, match="no clear place for its name"):
        render(document)


# --------------------------------------------------------------------------
# What is drawn
# --------------------------------------------------------------------------


def test_areas_are_written_in_the_plans_units() -> None:
    assert "22 m²" in render(house(areas=True))
    feet = house(areas=True, units="ft")
    for room in feet["rooms"]:
        room["area"] *= 10
    assert "220 ft²" in render(feet)
    assert "m²" not in render(house())


@pytest.mark.parametrize("side", FLOORPLAN_SIDES)
def test_north_draws_an_arrow_inside_the_canvas(side: str) -> None:
    svg = render(house(north=side))
    assert ">N<" in svg
    assert ">N<" not in render(house())


def test_every_room_and_door_is_its_own_group() -> None:
    """reelspec reveals a drawing group by group, in this order."""
    doors = [{"from": "outside", "to": "hall"}, {"from": "hall", "to": "bed"}]
    groups = re.findall(r'data-id="([^"]*)"', render(house(doors=doors)))
    assert groups == [
        "living",
        "kitchen",
        "bed",
        "hall",
        "bath",
        "outside-&gt;hall",
        "hall-&gt;bed",
    ]


def test_a_door_lights_the_rooms_it_joins() -> None:
    svg = render(house(doors=[{"from": "outside", "to": "hall"}]), items=True)
    assert 'data-ds-item="door:0" data-ds-with="[&quot;room:hall&quot;]"' in svg
    for room in HOUSE["rooms"]:
        assert f'data-ds-item="room:{room["id"]}"' in svg


def test_a_sketch_and_a_height_draw_too() -> None:
    assert render(house(sketch={"seed": 1})).startswith("<svg")
    drawing = drawn(house(height=200))
    assert drawing.scene.height <= 201


def test_two_outdoor_spaces_can_be_one_with_no_edge_between() -> None:
    document = house(layout=["living kitchen", "bed hall bath", "terrace garden"])
    document["rooms"] += [
        {"id": "terrace", "type": "outdoor", "area": 12},
        {"id": "garden", "type": "outdoor", "area": 12},
    ]
    fenced = plan_of(document)
    document["doors"] = [{"from": "terrace", "to": "garden", "type": "open"}]
    assert len(plan_of(document).edges) == len(fenced.edges) - 1


def test_a_room_and_a_door_with_nothing_to_draw_still_have_their_groups() -> None:
    document = house(doors=[{"from": "living", "to": "kitchen", "type": "open"}])
    for room in document["rooms"]:
        del room["text"]
    groups = re.findall(r'data-id="([^"]*)"', render(document))
    assert groups == ["living", "kitchen", "bed", "hall", "bath", "living-&gt;kitchen"]


def test_a_canvas_with_no_room_for_the_plan_is_a_fit_error() -> None:
    document = house(width=130, north="top")
    for room in document["rooms"]:
        del room["text"]
    with pytest.raises(FitError, match="no room for a plan beside its north arrow"):
        render(document)


def test_a_binding_height_is_kept() -> None:
    assert drawn(house(height=400, height_binding=True)).scene.height <= 400


@pytest.mark.parametrize("side", FLOORPLAN_SIDES)
def test_the_arrow_is_inside_a_low_drawing(side: str) -> None:
    document = house(height=30, north=side)
    for room in document["rooms"]:
        del room["text"]
    scene = drawn(document).scene
    assert extents(scene.primitives)[3] <= scene.height


def test_a_door_to_the_outside_still_opens_inwards() -> None:
    out = plan_of(house(doors=[{"from": "hall", "to": "outside"}])).openings[0]
    into = plan_of(house(doors=[{"from": "outside", "to": "hall"}])).openings[0]
    assert out.into == into.into
