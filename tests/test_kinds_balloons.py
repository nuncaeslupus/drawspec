"""`balloons` — comic balloons with tails to named speakers.

The promises are asserted on the geometry the renderer reports: every reference
renders without collisions or clipping, no two tails cross and none runs through a
balloon, text lies inside its outline, a tail stops short of its speaker, and a
butted balloon is cut flat on the frame. Each refusal is asserted at its pointer.
"""

from __future__ import annotations

import json
import math
from itertools import combinations, pairwise
from pathlib import Path
from typing import Any

import pytest

from drawspec import render
from drawspec.errors import FitError
from drawspec.kinds.balloons import (
    TAIL_SHARE,
    balloons_drawing,
    point_in_polygon,
    segment_box_distance,
    segment_distance,
)
from drawspec.schema import READABILITY_BUDGET, parse_document, validate_document
from drawspec.text import TextMeasurer
from drawspec.theme import load_theme

THEME = load_theme()
MEASURER = TextMeasurer(THEME.font.stacks(), search_paths=[])
REFERENCE = Path(__file__).resolve().parent.parent / "docs" / "reference"
REFERENCES = sorted(REFERENCE.glob("balloons-*.json"))


def drawing(source: dict[str, Any]) -> Any:
    return balloons_drawing(parse_document(source), THEME, MEASURER)


def document(**extra: Any) -> dict[str, Any]:
    found: dict[str, Any] = {
        "version": 1,
        "kind": "balloons",
        "speakers": [{"id": "a", "name": "Ana"}, {"id": "b", "name": "Ben"}],
        "balloons": [
            {"by": "a", "text": "Hello there, how are you?"},
            {"by": "b", "text": "Fine, thanks."},
            {"by": "a", "text": "Good to hear.", "type": "whisper"},
        ],
    }
    found.update(extra)
    return found


def problems(source: dict[str, Any]) -> list[tuple[str, str]]:
    return [(v.pointer, v.message) for v in validate_document(source)]


@pytest.mark.parametrize("path", REFERENCES, ids=lambda p: p.stem)
def test_every_reference_is_valid_and_renders_whole(path: Path) -> None:
    source = json.loads(path.read_text(encoding="utf-8"))
    assert not validate_document(source)
    svg = render(source)
    assert "<svg" in svg
    scene = drawing(source).scene
    for primitive in scene.primitives:
        for x, y in getattr(primitive, "points", ()):
            assert -0.5 <= x <= scene.width + 0.5 and -0.5 <= y <= scene.height + 0.5


@pytest.mark.parametrize("path", REFERENCES, ids=lambda p: p.stem)
def test_tails_never_cross_and_never_run_through_a_balloon(path: Path) -> None:
    placed = drawing(json.loads(path.read_text(encoding="utf-8"))).balloons
    tails = [(b.index, b.tail) for b in placed if b.tail]
    for (_, one), (_, two) in combinations(tails, 2):
        assert one and two and segment_distance(*one, *two) > 0
    for index, tail in tails:
        assert tail
        for other in placed:
            if other.index != index:
                assert segment_box_distance(tail[0], tail[1], other.box) > 0, (index, other.index)


@pytest.mark.parametrize("path", REFERENCES, ids=lambda p: p.stem)
def test_text_lies_inside_its_outline(path: Path) -> None:
    for placed in drawing(json.loads(path.read_text(encoding="utf-8"))).balloons:
        if not placed.outline:
            continue
        left, top, right, bottom = placed.text_box
        for corner in ((left, top), (right, top), (right, bottom), (left, bottom)):
            assert point_in_polygon(corner, placed.outline), (placed.index, corner)


def test_a_tail_stops_short_of_its_speaker() -> None:
    result = drawing(document())
    anchors = dict(result.speakers)
    for placed in result.balloons:
        assert placed.tail is not None and placed.target is not None
        start, end = placed.tail
        reach = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
        gap = ((placed.target[0] - start[0]) ** 2 + (placed.target[1] - start[1]) ** 2) ** 0.5
        assert reach <= TAIL_SHARE * gap + 1e-6
        assert placed.target in anchors.values()


def test_balloons_are_one_row_lower_each_in_reading_order() -> None:
    centres = [b.centre[1] for b in drawing(document()).balloons]
    assert centres == sorted(centres) and len(set(centres)) == 3


def test_a_balloon_sits_near_its_speakers_column() -> None:
    result = drawing(document())
    first, second = result.balloons[0], result.balloons[1]
    assert first.centre[0] < second.centre[0]


def test_joined_balloons_share_an_axis_and_one_outline() -> None:
    source = document(
        balloons=[
            {"by": "a", "text": "One"},
            {"by": "a", "text": "Two", "joined": True},
        ]
    )
    first, second = drawing(source).balloons
    assert first.centre[0] == second.centre[0]
    assert first.tail is None and second.tail is not None


def test_a_butted_balloon_is_cut_flat_on_the_frame() -> None:
    source = document(
        balloons=[{"by": "a", "text": "Against the wall", "butted": "left"}],
    )
    result = drawing(source)
    assert result.framed
    (placed,) = result.balloons
    assert min(x for x, _ in placed.outline) == pytest.approx(0.0)
    assert sum(1 for x, _ in placed.outline if abs(x) < 1e-6) >= 2


def test_an_off_panel_voice_points_its_short_tail_at_the_edge() -> None:
    source = {
        "version": 1,
        "kind": "balloons",
        "balloons": [{"from": "right", "text": "Is anybody there?"}],
    }
    result = drawing(source)
    (placed,) = result.balloons
    assert placed.tail is not None
    start, end = placed.tail
    assert end[0] > start[0]
    assert math.hypot(end[0] - start[0], end[1] - start[1]) <= 0.85 * (
        placed.box[3] - placed.box[1]
    )
    assert placed.target is not None
    assert placed.target[0] == pytest.approx(result.scene.width - 1.0)


def test_a_thought_has_three_shrinking_circles_toward_the_head() -> None:
    source = document(balloons=[{"by": "a", "type": "thought", "text": "Hmm."}])
    (placed,) = drawing(source).balloons
    radii = [r for _, _, r in placed.circles]
    assert len(radii) == 3 and radii == sorted(radii, reverse=True)


def test_italic_spans_are_drawn_italic_and_asterisks_elsewhere_are_text() -> None:
    svg = render(document(balloons=[{"by": "a", "text": "A *stressed* word"}]))
    assert 'font-style="italic"' in svg
    other = render({"version": 1, "kind": "flow", "nodes": [{"id": "a", "text": "a *b* c"}]})
    assert "italic" not in other and "*b*" in other


def test_captions_and_thoughts_are_set_in_italic_a_shout_in_bold() -> None:
    svg = render(
        document(
            balloons=[
                {"type": "caption", "text": "Later"},
                {"by": "a", "type": "shout", "text": "Stop"},
            ]
        )
    )
    assert 'font-style="italic"' in svg and 'font-weight="bold"' in svg


def test_upper_case_keeps_code_spans() -> None:
    svg = render(document(case="upper", balloons=[{"by": "a", "text": "run `ls` now"}]))
    assert "RUN" in svg and "ls</tspan>" in svg


def test_roundness_changes_the_outline() -> None:
    round_ = drawing(document(roundness=1))
    boxy = drawing(document(roundness=0))
    one, two = round_.balloons[0].outline, boxy.balloons[0].outline
    assert one != two


def test_the_script_is_the_text_form() -> None:
    from drawspec import render_text

    text = render_text(parse_document(document()))
    assert text.splitlines()[0].startswith("1. ANA: Hello there")
    assert "3. ANA (whisper): Good to hear." in text


@pytest.mark.parametrize(
    ("patch", "pointer"),
    [
        ({"balloons": [{"by": "a", "from": "left", "text": "x"}]}, "/balloons/0/from"),
        ({"balloons": [{"by": "zed", "text": "x"}]}, "/balloons/0/by"),
        ({"balloons": [{"by": "a", "text": "x", "joined": True}]}, "/balloons/0/joined"),
        (
            {"balloons": [{"by": "a", "text": "x"}, {"by": "b", "text": "y", "joined": True}]},
            "/balloons/1/joined",
        ),
        ({"balloons": [{"type": "caption", "text": "x", "tail": "straight"}]}, "/balloons/0/tail"),
        (
            {"balloons": [{"by": "a", "type": "thought", "tail": "curved", "text": "x"}]},
            "/balloons/0/tail",
        ),
        ({"balloons": [{"text": "x"}]}, "/balloons/0"),
        ({"balloons": [{"by": "a", "text": " ".join(["w"] * 41)}]}, "/balloons/0/text"),
        ({"balloons": [{"from": "left", "butted": "left", "text": "x"}]}, "/balloons/0/butted"),
        (
            {"balloons": [{"by": "a", "text": "x"}, {"by": "a", "text": "y", "butted": "top"}]},
            "/balloons/1/butted",
        ),
        ({"balloons": [{"by": "a", "text": "x", "butted": "bottom"}]}, "/balloons/0/butted"),
        ({"roundness": 1.5}, "/roundness"),
        ({"speakers": [{"id": "a", "name": "A"}, {"id": "a", "name": "B"}]}, "/speakers/1/id"),
        (
            {"speakers": [], "figures": True, "balloons": [{"text": "x", "tail": "none"}]},
            "/figures",
        ),
    ],
)
def test_refusals_are_at_their_pointers(patch: dict[str, Any], pointer: str) -> None:
    assert pointer in [p for p, _ in problems(document(**patch))]


@pytest.mark.parametrize(
    ("entry", "word"),
    [
        ({"x": 3}, "placement"),
        ({"width": 3}, "text decides"),
        ({"angle": 3}, "tails follow"),
        ({"roundness": 0.5}, "one balloon shape"),
        ({"font": "serif"}, "lettering"),
        ({"sfx": "BOOM"}, "sound effects"),
        ({"underline": True}, "lettering"),
    ],
)
def test_fields_an_author_reaches_for_are_refused_with_the_reason(
    entry: dict[str, Any], word: str
) -> None:
    source = document(balloons=[{"by": "a", "text": "x", **entry}])
    found = problems(source)
    assert any(word in message for _, message in found), found


def test_edges_are_refused() -> None:
    assert any("tail" in m for _, m in problems(document(edges=[])))


def test_the_budget_is_twelve_balloons_and_six_speakers() -> None:
    assert dict(READABILITY_BUDGET["balloons"]) == {"balloons": 12, "speakers": 6}
    too_many = document(balloons=[{"by": "a", "text": "x"}] * 13)
    assert "/balloons/12" in [p for p, _ in problems(too_many)]


def test_twelve_balloons_across_six_speakers_still_lay_out() -> None:
    speakers = [{"id": f"s{i}", "name": f"S{i}"} for i in range(6)]
    balloons = [{"by": f"s{(i * 5) % 6}", "text": f"Number {i} is a few words."} for i in range(12)]
    result = drawing({"version": 1, "kind": "balloons", "speakers": speakers, "balloons": balloons})
    assert len(result.balloons) == 12


def test_a_word_wider_than_the_balloon_is_a_fit_error() -> None:
    source = document(balloons=[{"by": "a", "text": "x" * 400}])
    with pytest.raises(FitError):
        drawing(source)


def test_a_tail_is_a_wedge_scaled_to_its_balloon() -> None:
    source = document(balloons=[{"by": "a", "text": "A fairly long line of speech here."}])
    (placed,) = drawing(source).balloons
    assert placed.tail is not None
    height = placed.box[3] - placed.box[1]
    length = math.hypot(
        placed.tail[1][0] - placed.tail[0][0], placed.tail[1][1] - placed.tail[0][1]
    )
    assert 0.2 * height <= length <= 0.9 * (height - length)


def test_a_radio_zigzag_has_evenly_spaced_teeth() -> None:
    source = document(
        balloons=[{"by": "a", "type": "radio", "tail": "none", "text": "Radio check."}]
    )
    (placed,) = drawing(source).balloons
    points = placed.outline
    cx, cy = placed.centre
    tips = points[1::2]
    gaps = [
        math.hypot(tips[i][0] - tips[i - 1][0], tips[i][1] - tips[i - 1][1])
        for i in range(len(tips))
    ]
    assert max(gaps) < 1.3 * min(gaps), (cx, cy, gaps)


def test_the_irregular_outlines_are_deterministic() -> None:
    source = document(
        balloons=[
            {"by": "a", "type": kind, "tail": "none", "text": "Same every time."}
            for kind in ("thought", "shout", "weak")
        ]
    )
    assert [p.outline for p in drawing(source).balloons] == [
        p.outline for p in drawing(source).balloons
    ]


def test_a_tail_is_thin_where_it_meets_the_balloon() -> None:
    from drawspec.kinds.balloons import _tail_path

    for style in ("curved", "snake"):
        path = _tail_path(style, (-5.0, 0.0), (5.0, 0.0), (0.0, 40.0), 5.0, 8.0)
        assert path[0] == (-5.0, 0.0) and path[-1] == (5.0, 0.0)
        # Past the base the tail only narrows toward its point.
        widths = [abs(path[k][0] - path[-1 - k][0]) for k in range(1, len(path) // 2)]
        assert max(widths) <= 10.5, style


def test_a_snake_tail_kinks_like_a_bolt() -> None:
    from drawspec.kinds.balloons import _tail_path

    path = _tail_path("snake", (-5.0, 0.0), (5.0, 0.0), (0.0, 40.0), 5.0, 8.0)
    centre = [(path[k][0] + path[-1 - k][0]) / 2 for k in range(1, len(path) // 2)]
    assert max(centre) > 4 and min(centre) < -4  # out one way, then the other


def test_the_tintin_style_notches_the_corners_and_snakes_the_tails() -> None:
    source = document(style="tintin")
    parsed = parse_document(source)
    assert parsed.balloon_corners == "notched" and parsed.balloon_case == "upper"
    assert {item.tail for item in parsed.balloon_items} == {"snake"}
    round_ = drawing(document(style="tintin", corners="round")).balloons[0].outline
    notched = drawing(source).balloons[0].outline
    assert len(notched) > len(round_) // 2 and notched != round_
    # A notch is concave: some vertex lies inside the box's corner region it cuts out.
    left, top, right, bottom = drawing(source).balloons[0].box
    near = [p for p in notched if abs(p[0] - right) < 1 or abs(p[0] - left) < 1]
    assert near and all(top <= p[1] <= bottom for p in near)


def test_a_cloud_is_overlapping_arcs_with_smooth_radii() -> None:
    from drawspec.kinds.balloons import _cloud, _shape, _Stream

    parsed = parse_document(
        document(balloons=[{"by": "a", "type": "thought", "text": "A long thought in a cloud."}])
    )
    shape = _shape(0, parsed.balloon_items[0], parsed, 600.0, THEME, MEASURER)
    points = _cloud(shape, _Stream(0))
    # Many arcs, and no long straight run between points.
    assert len(points) >= 40
    steps = [math.dist(points[k], points[k - 1]) for k in range(len(points))]
    assert max(steps) < 0.5 * shape.size * 2.6 * 2  # no long flat run


def test_the_trail_of_a_thought_bends_toward_its_speaker() -> None:
    from drawspec.kinds.balloons import _trail

    (x1, y1, r1), (x2, y2, r2), (x3, y3, r3) = _trail((0.0, 0.0), (60.0, 80.0), 16.0, 12.0)
    assert r1 > r2 > r3
    chord = (x3 - x1) * (y2 - y1) - (y3 - y1) * (x2 - x1)
    assert abs(chord) > 1.0  # not on a straight line


def test_corners_and_snake_are_refused_where_they_make_no_sense() -> None:
    assert problems(document(corners="pointy"))
    source = document(balloons=[{"by": "a", "type": "thought", "tail": "snake", "text": "Hm."}])
    assert any(pointer.endswith("/tail") for pointer, _ in problems(source))
    assert any(
        "corners" in message
        for _, message in problems(
            document(balloons=[{"by": "a", "corners": "notched", "text": "Hi."}])
        )
    )


def _tailless(**entry: Any) -> dict[str, Any]:
    return {
        "version": 1,
        "kind": "balloons",
        "balloons": [{"text": "Hello", "tail": "none", **entry}],
    }


def test_a_tailless_grid_has_nothing_to_butt_against() -> None:
    # Was a ValueError at render time (an empty outline clipped at a zero limit).
    source = _tailless(butted="bottom")
    assert "/balloons/0/butted" in [p for p, _ in problems(source)]


def test_speakerless_tailless_balloons_cannot_be_joined() -> None:
    source = _tailless()
    source["balloons"].append({"text": "More", "tail": "none", "joined": True})
    assert "/balloons/1/joined" in [p for p, _ in problems(source)]


def test_the_tailless_grid_uses_fewer_columns_when_outlines_are_wide() -> None:
    text = " ".join(["word"] * 38)
    source = {
        "version": 1,
        "kind": "balloons",
        "balloons": [{"text": text, "tail": "none", "aspect": "wide"}] * 4,
    }
    outlines = [
        p for p in drawing(source).scene.primitives if hasattr(p, "points") and len(p.points) > 8
    ]
    spans = [(min(x for x, _ in p.points), max(x for x, _ in p.points)) for p in outlines]
    tops = [min(y for _, y in p.points) for p in outlines]
    for (i, (left, right)), (j, (other_left, other_right)) in combinations(enumerate(spans), 2):
        if abs(tops[i] - tops[j]) < 1.0:
            assert right <= other_left or other_right <= left


def test_a_butted_balloon_whose_tail_cannot_clear_the_one_before_is_refused() -> None:
    first = {"from": "top", "text": " ".join(["word"] * 38), "butted": "right", "tail": "straight"}
    source = {"version": 1, "kind": "balloons", "balloons": [first, dict(first)]}
    with pytest.raises(FitError) as caught:
        drawing(source)
    assert caught.value.pointer == "/balloons/1/butted"


def test_intra_word_asterisks_count_as_one_word() -> None:
    text = " ".join(["a*b*c"] * 14)
    source = document(balloons=[{"by": "a", "text": text}])
    assert "/balloons/0/text" not in [p for p, _ in problems(source)]


def test_an_empty_speaker_id_is_refused() -> None:
    source = document(speakers=[{"id": "", "name": "Ana"}], balloons=[{"by": "", "text": "Hi"}])
    assert "/speakers/0/id" in [p for p, _ in problems(source)]


def test_roundness_with_notched_corners_is_refused_and_overrides_tintin_default() -> None:
    assert "/roundness" in [p for p, _ in problems(document(roundness=0.5, corners="notched"))]
    parsed = parse_document(document(style="tintin", roundness=1))
    assert parsed.balloon_corners == "round"
    assert parse_document(document(style="tintin")).balloon_corners == "notched"


def test_seven_speakers_are_refused() -> None:
    speakers = [{"id": f"s{i}", "name": f"S{i}"} for i in range(7)]
    source = document(speakers=speakers, balloons=[{"by": "s0", "text": "x"}])
    assert "/speakers/6" in [p for p, _ in problems(source)]


def test_a_tailless_balloon_wider_than_the_drawing_is_refused() -> None:
    balloon = {"text": "\n".join(["x"] * 40), "tail": "none"}
    source = {"version": 1, "kind": "balloons", "balloons": [balloon]}
    with pytest.raises(FitError) as caught:
        drawing(source)
    assert caught.value.pointer == "/balloons/0/text"


def test_square_corners_draw_a_plain_rectangle() -> None:
    source = document(corners="square", balloons=[{"by": "a", "tail": "none", "text": "Hello."}])
    placed = drawing(source).balloons[0]
    left, top, right, bottom = placed.box
    for corner in ((left, top), (right, top), (right, bottom), (left, bottom)):
        assert any(math.dist(corner, p) < 1e-6 for p in placed.outline), corner
    assert all(
        min(abs(p[0] - left), abs(p[0] - right)) < 1e-6
        or min(abs(p[1] - top), abs(p[1] - bottom)) < 1e-6
        for p in placed.outline
    )
    assert "/roundness" in [p for p, _ in problems(document(roundness=0.5, corners="square"))]


def test_a_touching_trail_touches_and_an_apart_trail_has_small_gaps() -> None:
    thought = {"by": "a", "type": "thought", "text": "Hmm, let me think about it."}
    for trail, touching in (("touching", True), ("apart", False)):
        circles = drawing(document(trail=trail, balloons=[thought])).balloons[0].circles
        assert len(circles) == 3
        for (x0, y0, r0), (x1, y1, r1) in pairwise(circles):
            gap = math.dist((x0, y0), (x1, y1)) - r0 - r1
            if touching:
                assert abs(gap) < 1e-6, gap
            else:
                assert 0 < gap < 0.6 * r1, gap
    assert "/trail" in [p for p, _ in problems(document(trail="near"))]


def test_a_snake_tail_ends_in_its_shortest_stroke() -> None:
    from drawspec.kinds.balloons import JAGGED_STOPS, snake_spine

    for stops in (None, JAGGED_STOPS):
        for bow in (4.0, -4.0, 9.0):
            args = (stops,) if stops else ()
            spine = snake_spine((0.0, 0.0), (-30.0, 50.0), bow, *args)
            strokes = [math.dist(p, q) for p, q in pairwise(spine)]
            assert len(strokes) >= 3 and strokes[-1] < min(strokes[:-1]), strokes


def test_a_tail_leaves_the_side_away_from_its_speaker_and_crosses_diagonally() -> None:
    for kind in ("curved", "straight", "snake"):
        source = document(
            balloons=[
                {"by": "a", "tail": kind, "text": "Over here, to the left of me."},
                {"by": "b", "tail": kind, "text": "And over here, on the right."},
            ]
        )
        found = drawing(source)
        for placed, speaker in zip(found.balloons, ("a", "b"), strict=True):
            assert placed.tail is not None and placed.target is not None
            (sx, sy), (ex, ey) = placed.tail
            toward = 1.0 if placed.target[0] > placed.centre[0] else -1.0
            assert (sx - placed.centre[0]) * toward < 0, (kind, speaker)  # far side
            assert (ex - sx) * toward > 0 and ey > sy  # crosses toward the speaker
            degrees = math.degrees(math.atan2(abs(ex - sx), ey - sy))
            assert 30 <= degrees <= 61, (kind, speaker, degrees)


def test_a_shout_has_a_jagged_tail_unless_it_is_straight() -> None:
    def tail_points(tail: str | None) -> int:
        shout: dict[str, Any] = {"by": "a", "type": "shout", "text": "Stop!"}
        if tail:
            shout["tail"] = tail
        found = drawing(document(balloons=[shout]))
        return len(found.balloons[0].outline)

    assert tail_points(None) > tail_points("straight") + 4
    assert tail_points("curved") == tail_points(None) == tail_points("snake")
