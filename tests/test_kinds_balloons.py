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

    for style in ("curved", "snake", "bolt"):
        path = _tail_path(style, (-5.0, 0.0), (5.0, 0.0), (0.0, 40.0), 5.0, 8.0)
        assert path[0] == (-5.0, 0.0) and path[-1] == (5.0, 0.0)
        # Past the base the tail only narrows toward its point.
        widths = [abs(path[k][0] - path[-1 - k][0]) for k in range(1, len(path) // 2)]
        assert max(widths) <= 10.5, style


def _angle(p: tuple[float, float], q: tuple[float, float]) -> float:
    return math.degrees(math.atan2(q[0] - p[0], q[1] - p[1]))


def test_a_snake_tail_is_one_bolt_aimed_at_the_speaker() -> None:
    from drawspec.kinds.balloons import snake_spine

    for seed in range(12):
        for side in (1.0, -1.0):
            foot, tip = (0.0, 0.0), (-30.0, 50.0)
            spine = snake_spine(foot, tip, side, seed)
            assert len(spine) == 4 and spine[0] == foot and spine[-1] == tip
            first, jog, last = (_angle(p, q) for p, q in pairwise(spine))
            aim = _angle(foot, tip)
            # It leaves heading toward the speaker and comes back to head there.
            assert abs(first - aim) < 20 and abs(last - aim) < 20, (seed, side)
            # The jog turns 60 to 100 degrees off the way it was going.
            turn = abs((jog - first + 180) % 360 - 180)
            assert 55 <= turn <= 105, (seed, side, turn)
            strokes = [math.dist(p, q) for p, q in pairwise(spine)]
            assert strokes[2] < strokes[0], strokes  # the point's stroke is the shorter
            assert 0.05 * 58 < strokes[1] < 0.25 * 58, strokes  # a short jog
            along = math.dist(foot, spine[1]) / math.dist(foot, tip)
            assert 0.4 <= along <= 0.6, along
    # Each balloon has its own few degrees of difference, the same every time.
    a, b = (
        snake_spine((0.0, 0.0), (0.0, 50.0), 1.0, 1),
        snake_spine((0.0, 0.0), (0.0, 50.0), 1.0, 2),
    )
    assert a != b and a == snake_spine((0.0, 0.0), (0.0, 50.0), 1.0, 1)


def test_a_bolt_has_two_angular_joints_and_curved_fragments_bending_the_same_way() -> None:
    from drawspec.kinds.balloons import bolt_fragments

    for seed in range(12):
        for side in (1.0, -1.0):
            foot, tip = (0.0, 0.0), (-30.0, 50.0)
            parts = bolt_fragments(foot, tip, side, seed)
            assert len(parts) == 3 and parts[0][0] == foot and parts[-1][-1] == tip
            assert parts[0][-1] == parts[1][0] and parts[1][-1] == parts[2][0]
            bows = []
            for part in parts:
                (x0, y0), (x1, y1) = part[0], part[-1]
                chord = math.dist(part[0], part[-1])
                off = [((x - x0) * (y1 - y0) - (y - y0) * (x1 - x0)) / chord for x, y in part]
                assert max(abs(o) for o in off) > 0.01 * chord, (seed, side)  # curved
                assert max(abs(o) for o in off) < 0.2 * chord  # but only slightly
                signs = {o > 0 for o in off[1:-1]}
                assert len(signs) == 1  # one bend, never an S
                bows.append(signs.pop())
            assert len(set(bows)) == 1, (seed, side, bows)  # all bend the same way
            # The joints are angles; inside a fragment the line turns gently.
            joints = [_turns([parts[k][-2], parts[k][-1], parts[k + 1][1]])[0] for k in range(2)]
            assert all(35 <= j <= 150 for j in joints), (seed, side, joints)
            for part in parts:
                assert max(_turns(part)) < 20
            lengths = [math.dist(p[0], p[-1]) for p in parts]
            assert lengths[1] < lengths[0] < lengths[2]  # the jog is shortest, the point's longest
            assert 0.09 <= lengths[1] / sum(lengths) <= 0.16, (seed, side, lengths)
    assert bolt_fragments((0.0, 0.0), (0.0, 50.0), 1.0, 1) != bolt_fragments(
        (0.0, 0.0), (0.0, 50.0), 1.0, 2
    )


def _turns(points: list[tuple[float, float]]) -> list[float]:
    out = []
    for p, q, r in zip(points, points[1:], points[2:], strict=False):
        one = math.atan2(q[1] - p[1], q[0] - p[0])
        two = math.atan2(r[1] - q[1], r[0] - q[0])
        out.append(abs(math.degrees((two - one + math.pi) % (2 * math.pi) - math.pi)))
    return out


def test_a_snake_tail_is_a_smooth_s_and_a_radios_stays_a_sharp_bolt() -> None:
    from drawspec.kinds.balloons import _tail_path

    base_a, base_b, tip = (0.0, 0.0), (8.0, 0.0), (-6.0, 60.0)
    for seed in range(8):
        snake = _tail_path("snake", base_a, base_b, tip, 4.0, 1.0, seed)
        edge = snake[1 : snake.index(tip)]  # one side, between the base and the point
        assert len(edge) > 12
        assert max(_turns(edge)) < 30, (seed, max(_turns(edge)))  # no sharp interior corner
        assert math.dist(snake[snake.index(tip)], tip) == 0
    radio = _tail_path("radio", base_a, base_b, tip, 4.0, 1.0)
    assert max(_turns(radio[: radio.index(tip) + 1])) > 50


def test_every_tintin_balloon_has_the_same_small_corner() -> None:
    texts = ["Hi.", "A rather longer line that wraps onto a second and a third line of text."]

    def corner(corners: str, text: str) -> float:
        source = document(
            style="tintin",
            corners=corners,
            balloons=[{"by": "a", "text": text, "tail": "none"}],
        )
        placed = drawing(source).balloons[0]
        left, top = placed.box[0], placed.box[1]
        # The distance from the box's top left corner to the outline: the notch's radius,
        # or, for a rounded corner of radius r, r (sqrt 2 - 1).
        return min(math.dist((left, top), p) for p in placed.outline)

    for corners in ("notched", "round"):
        found = [corner(corners, text) for text in texts]
        assert abs(found[0] - found[1]) < 0.3, (corners, found)
        body = THEME.scale["body"]
        assert 0.04 * body < found[0] < 0.4 * body, (corners, found)


def test_a_bolt_tail_never_crosses_itself() -> None:
    from drawspec.kinds.balloons import _tail_path, segments_cross

    for kind in ("snake", "radio"):
        for seed in range(12):
            for side in (8.0, -8.0):
                path = _tail_path(kind, (-5.0, 0.0), (5.0, 0.0), (-20.0, 60.0), 5.0, side, seed)
                edges = list(pairwise(path))
                for i, (p, q) in enumerate(edges):
                    for r, t in edges[i + 2 :]:
                        if (r, t) != (path[-1], path[0]):
                            assert not segments_cross(p, q, r, t), (kind, seed, side)


def test_the_tintin_style_notches_the_corners_and_snakes_the_tails() -> None:
    source = document(style="tintin")
    parsed = parse_document(source)
    assert parsed.balloon_corners == "notched" and parsed.balloon_case == "upper"
    assert {item.tail for item in parsed.balloon_items} == {"bolt"}
    round_ = drawing(document(style="tintin", corners="round")).balloons[0].outline
    notched = drawing(source).balloons[0].outline
    assert len(notched) > len(round_) // 2 and notched != round_
    # A notch is concave: some vertex lies inside the box's corner region it cuts out.
    left, top, right, bottom = drawing(source).balloons[0].box
    near = [p for p in notched if abs(p[0] - right) < 1 or abs(p[0] - left) < 1]
    assert near and all(top <= p[1] <= bottom for p in near)


def test_a_cloud_is_many_small_arcs_on_an_elliptical_silhouette() -> None:
    from drawspec.kinds.balloons import _cloud, _cloud_layout, _shape, _Stream

    for text in ("Hm.", "A long thought in a cloud.", "word " * 30):
        parsed = parse_document(
            document(balloons=[{"by": "a", "type": "thought", "text": text.strip()}])
        )
        shape = _shape(0, parsed.balloon_items[0], parsed, 600.0, THEME, MEASURER)
        count, mean = _cloud_layout(shape.a, shape.b, shape.n, shape.size)
        assert 14 <= count <= 24
        # Small beside the ellipse, so its silhouette survives.
        assert mean < 0.4 * min(shape.a, shape.b) or count == 14
        points = _cloud(shape, _Stream(0))
        assert len(points) >= 8 * count
        steps = [math.dist(points[k], points[k - 1]) for k in range(len(points))]
        assert max(steps) < 1.2 * mean  # no long flat run
        # Nothing strays past a bump's reach of the base ellipse.
        far = max(
            abs((abs(x / shape.a) ** shape.n + abs(y / shape.b) ** shape.n) ** (1 / shape.n) - 1)
            * min(shape.a, shape.b)
            for x, y in points
        )
        assert far <= 1.25 * mean


def test_the_bumps_of_a_cloud_vary_only_modestly() -> None:
    from drawspec.kinds.balloons import CLOUD_VARY

    assert 0.15 <= CLOUD_VARY <= 0.2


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


def test_a_tail_leaves_the_side_away_from_its_speaker_and_crosses_diagonally() -> None:
    for kind in ("curved", "straight", "snake", "bolt"):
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


def test_a_shout_has_one_plain_wedge_of_a_tail_whatever_its_tail() -> None:
    def outline(tail: str | None) -> tuple[tuple[float, float], ...]:
        shout: dict[str, Any] = {"by": "a", "type": "shout", "text": "Stop!"}
        if tail:
            shout["tail"] = tail
        return tuple(drawing(document(balloons=[shout])).balloons[0].outline)

    assert (
        outline("curved")
        == outline(None)
        == outline("snake")
        == outline("bolt")
        == outline("straight")
    )


def test_a_shout_ring_and_tail_are_one_heavy_outline_with_spikes_beside_the_tail() -> None:
    shout: dict[str, Any] = {"by": "a", "type": "shout", "text": "Stop!"}
    found = drawing(document(balloons=[shout]))
    theme = THEME.balloons
    drawn = [p for p in found.scene.primitives if hasattr(p, "points")]
    # Ring and tail are one polygon in the one heavy weight, with no thinner line over it.
    assert [(type(p).__name__, p.role) for p in drawn] == [("Polygon", theme.shout_stroke)]

    def relative(source: dict[str, Any]) -> list[tuple[float, float]]:
        placed = drawing(document(balloons=[source])).balloons[0]
        return [(x - placed.centre[0], y - placed.centre[1]) for x, y in placed.outline]

    def spikes(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        radii = [math.hypot(*p) for p in points]
        return [
            points[k]
            for k in range(len(points))
            if radii[k] > radii[k - 1] and radii[k] >= radii[(k + 1) % len(points)]
        ]

    bare = relative({**shout, "tail": "none"})
    tailed = relative(shout)
    # The tail is one more spike of the ring, replacing exactly one: the other spikes of the
    # full ring are all still on the outline, and the ring's valleys all are, so the tail's
    # base runs from one valley to the next, one spike base wide like the others.
    gone = [t for t in spikes(bare) if min(math.dist(t, p) for p in tailed) > 1e-6]
    assert len(gone) == 1
    assert len(spikes(tailed)) == len(spikes(bare))
    bare_ring = [p for p in bare]
    peak = bare_ring.index(gone[0])
    before, after = bare_ring[peak - 1], bare_ring[(peak + 1) % len(bare_ring)]
    for valley in (before, after):
        assert min(math.dist(valley, p) for p in tailed) < 1e-6
    at = tailed.index(before)
    assert tailed[at + 2] == after or math.dist(tailed[at + 2], after) < 1e-6  # tip, then valley
    tip = tailed[at + 1]
    assert math.hypot(*tip) > max(math.hypot(*t) for t in spikes(bare))  # a longer spike


def test_the_spikes_of_a_shout_vary_by_a_quarter_at_most() -> None:
    from drawspec.kinds.balloons import SHOUT_LEAST, SHOUT_MOST, SHOUT_VARY, _burst, _Stream

    assert SHOUT_LEAST >= 16 and SHOUT_MOST <= 28 and SHOUT_VARY <= 0.25
    points = _burst(60.0, 30.0, 2.0, 14.0, _Stream(3))
    valleys, tips = points[0::2], points[1::2]
    assert 16 <= len(tips) <= 28
    heights = [
        math.hypot(*t) - (math.hypot(*v) + math.hypot(*w)) / 2
        for t, v, w in zip(tips, valleys, valleys[1:] + valleys[:1], strict=True)
    ]
    assert max(heights) < 1.7 * min(heights)


def test_a_weak_tail_is_a_thin_wedge_whose_edges_share_a_small_wobble() -> None:
    from drawspec.kinds.balloons import _tail_path

    path = _tail_path("weak", (-4.0, 0.0), (4.0, 0.0), (0.0, 60.0), 4.0, 0.0, 0, 15.0)
    at = path.index((0.0, 60.0))
    left, right = path[1:at], path[:at:-1][1:]
    offsets = [x - (-4.0 * (1 - y / 60.0)) for x, y in left]
    signs = [o > 0.05 for o in offsets if abs(o) > 0.05]
    changes = sum(1 for a, b in pairwise(signs) if a != b)
    assert changes >= 3  # several small waves, not one bend
    assert max(abs(o) for o in offsets) < 0.2 * 15.0  # low
    gaps = [r[0] - left_[0] for left_, r in zip(left, right, strict=True)]
    assert all(g1 >= g2 - 1e-6 for g1, g2 in pairwise(gaps))  # still a wedge


def test_a_shout_from_the_top_points_its_spike_up() -> None:
    source = document(balloons=[{"from": "top", "type": "shout", "text": "HEY THERE!"}])
    start, tip = drawing(source).balloons[0].tail or ((0.0, 0.0), (0.0, 0.0))
    assert tip[1] < start[1] and abs(tip[0] - start[0]) < abs(tip[1] - start[1])


def test_tails_a_radio_or_weak_balloon_cannot_draw_are_refused() -> None:
    for kind in ("radio", "weak"):
        source = document(balloons=[{"by": "a", "type": kind, "tail": "snake", "text": "Hi"}])
        assert "/balloons/0/tail" in [p for p, _ in problems(source)]


def test_a_caption_label_is_refused() -> None:
    source = document(balloons=[{"type": "caption", "label": "n", "text": "Later"}])
    assert "/balloons/0/label" in [p for p, _ in problems(source)]


def test_joined_balloons_on_opposite_butted_sides_are_refused() -> None:
    first = {"by": "a", "text": "One", "butted": "left"}
    second = {"by": "a", "text": "Two", "butted": "right", "joined": True}
    source = document(balloons=[first, second])
    assert "/balloons/1/butted" in [p for p, _ in problems(source)]


def test_punctuation_after_emphasis_stays_in_its_word() -> None:
    source = document(balloons=[{"by": "a", "text": " ".join(["*hello*,"] * 21)}])
    words = [m for p, m in problems(source) if p == "/balloons/0/text"]
    assert not any("42" in m for m in words)


def test_a_joined_chain_with_two_butted_sides_is_refused() -> None:
    chain = [
        {"by": "a", "text": "One", "butted": "left"},
        {"by": "a", "text": "Two", "joined": True},
        {"by": "a", "text": "Three", "joined": True, "butted": "right"},
    ]
    assert "/balloons/2/butted" in [p for p, _ in problems(document(balloons=chain))]


def test_a_grid_label_wider_than_the_drawing_is_refused() -> None:
    balloon = {
        "text": "i",
        "tail": "none",
        "size": "small",
        "aspect": "tall",
        "label": "`WWWWWWWWWWWW`",
    }
    source = {"version": 1, "kind": "balloons", "width": 60, "balloons": [balloon]}
    with pytest.raises(FitError) as caught:
        drawing(source)
    assert caught.value.pointer == "/balloons/0/label"
