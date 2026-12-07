"""`chat` — a messaging-app conversation.

The promises: every reference is valid and renders without collisions or clipping;
my messages sit on the right and theirs on the left; a bubble is no wider than three
quarters of the column; the composer's corners are concentric with the frame's; a
group's inner corners are small; `mono` paints only with the page's ink. Each refusal
is asserted at its pointer, and the transcript is the text form.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from clipping import clipped
from collisions import collisions

from drawspec import render, render_text
from drawspec.errors import FitError
from drawspec.kinds.chat import bubble_outline, chat_scene, emoji_only
from drawspec.scene import Path as Outline
from drawspec.scene import Polygon, TextLine
from drawspec.schema import READABILITY_BUDGET, parse_document, validate_document
from drawspec.text import TextMeasurer
from drawspec.theme import load_theme

THEME = load_theme()
MEASURER = TextMeasurer(THEME.font.stacks(), search_paths=[])
REFERENCE = Path(__file__).resolve().parent.parent / "docs" / "reference"
REFERENCES = sorted(REFERENCE.glob("chat-*.json"))


def document(**extra: Any) -> dict[str, Any]:
    found: dict[str, Any] = {
        "version": 1,
        "kind": "chat",
        "people": [{"id": "me", "name": "Me"}, {"id": "ana", "name": "Ana"}],
        "messages": [
            {"from": "ana", "time": "10:00", "text": "Hello there!"},
            {"from": "ana", "time": "10:00", "text": "Are you coming tonight?"},
            {"from": "me", "time": "10:01", "text": "Yes, at eight.", "status": "read"},
        ],
    }
    found.update(extra)
    return found


def problems(source: dict[str, Any]) -> list[tuple[str, str]]:
    return [(v.pointer, v.message) for v in validate_document(source)]


def scene(source: dict[str, Any]) -> Any:
    return chat_scene(parse_document(source), THEME, MEASURER)


@pytest.mark.parametrize("path", REFERENCES, ids=lambda p: p.stem)
def test_every_reference_is_valid_and_renders_clean(path: Path) -> None:
    source = json.loads(path.read_text(encoding="utf-8"))
    assert not validate_document(source)
    svg = render(source)
    assert not collisions(svg)
    assert not clipped(svg)
    assert render_text(parse_document(source)).strip()


def test_there_are_at_least_three_references() -> None:
    assert len(REFERENCES) >= 3


def _message_lines(source: dict[str, Any]) -> dict[str, list[float]]:
    """Each message's text x positions, by the words it starts with."""
    drawn = scene(source)
    found: dict[str, list[float]] = {}
    for primitive in drawn.primitives:
        if isinstance(primitive, TextLine) and primitive.item and primitive.level == "body":
            text = "".join(span.text for span in primitive.spans)
            found.setdefault(text, []).append(primitive.x)
    return found


def test_mine_right_and_theirs_left() -> None:
    lines = _message_lines(document())
    middle = scene(document()).width / 2
    assert lines["Hello there!"][0] < middle
    assert lines["Yes, at eight."][0] > middle / 2
    assert lines["Yes, at eight."][0] > lines["Hello there!"][0]


def test_with_no_me_everyone_is_on_the_left() -> None:
    source = document(people=[{"id": "ana", "name": "Ana"}, {"id": "ben", "name": "Ben"}])
    source["messages"] = [
        {"from": "ana", "text": "One"},
        {"from": "ben", "text": "Two"},
    ]
    lines = _message_lines(source)
    assert lines["One"][0] == lines["Two"][0]


def test_a_bubble_is_at_most_three_quarters_of_the_column() -> None:
    long = " ".join(["word"] * 50)
    source = document(messages=[{"from": "ana", "text": long}], frame="none")
    drawn = scene(source)
    bubbles = [
        p
        for p in drawn.primitives
        if isinstance(p, Polygon) and p.item and p.item.key == "message:1"
    ]
    xs = [x for x, _ in bubbles[0].points]
    assert max(xs) - min(xs) <= 0.75 * drawn.width + 1


def test_inner_corners_of_a_group_are_small() -> None:
    plain = bubble_outline(0, 0, 100, 30, (13, 13, 13, 13), "", 11, False)
    grouped = bubble_outline(0, 0, 100, 30, (4, 13, 13, 4), "", 11, False)
    # The small corner leaves the outline nearer the box's corner.
    assert min(x + y for x, y in grouped) < min(x + y for x, y in plain)


@pytest.mark.parametrize("tail", ["first", "last"])
@pytest.mark.parametrize("right", [False, True])
def test_a_tail_reaches_out_of_the_sender_side(tail: str, right: bool) -> None:
    points = bubble_outline(100, 0, 80, 30, (13, 13, 13, 13), tail, 11, right)
    xs = [x for x, _ in points]
    if right:
        assert max(xs) > 180
    else:
        assert min(xs) < 100
    # The outline is one shape: no edge jumps across the bubble.
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1], strict=True):
        assert abs(x1 - x0) < 90 and abs(y1 - y0) < 31


def test_the_composer_is_concentric_with_the_frame() -> None:
    from drawspec.kinds.chat import COMPOSER, INSET

    source = document(composer="Message")
    drawn = scene(source)
    body = THEME.scale["body"]
    frame = [p for p in drawn.primitives if isinstance(p, Outline) and p.closed][-1]
    radius = (COMPOSER / 2 + INSET) * body
    # The frame's top-left arc starts `radius` down the left side.
    assert min(y for x, y in frame.points if x == 0.0) == pytest.approx(radius, abs=0.05)


def test_mono_paints_only_with_the_ink() -> None:
    svg = render(document(colors="mono", header={"name": "Ana"}, composer="Message"))
    for colour in THEME.chat.colours:
        assert colour not in svg


def test_color_is_the_scheme() -> None:
    svg = render(document(scheme="green"))
    background, tint, _, tick = THEME.chat.schemes["green"]
    assert background in svg and tint in svg and tick in svg


def test_solid_bubbles_have_white_words() -> None:
    svg = render(document(fill="solid", scheme="violet"))
    assert THEME.chat.schemes["violet"][2] in svg
    assert 'fill="#ffffff"><tspan>Yes, at eight.' in svg


@pytest.mark.parametrize(
    ("text", "count"),
    [("🎉", 1), ("🎉🎂", 2), ("👍🏽", 1), ("❤️", 1), ("hi 🎉", 0), ("🎉🎉🎉🎉", 0), ("", 0)],
)
def test_emoji_only(text: str, count: int) -> None:
    assert emoji_only(text) == count


def test_items_are_messages_and_people() -> None:
    svg = render(document(avatars="always"), items=True)
    assert 'data-ds-item="message:1"' in svg
    assert 'data-ds-item="person:ana"' in svg


def test_flat_puts_everyone_left_with_avatars() -> None:
    lines = _message_lines(document(style="flat"))
    assert lines["Hello there!"][0] == lines["Yes, at eight."][0]
    svg = render(document(style="flat"))
    assert ">A<" in svg  # Ana's initial in her avatar


def test_the_transcript() -> None:
    source = document()
    source["messages"] = [
        {"date": "Today"},
        {"note": "Ana joined"},
        *source["messages"],
        {"from": "ana", "text": "Great", "reply": 3, "reactions": ["🎉 2"]},
        {"unread": 1},
        {"typing": "ana"},
    ]
    text = render_text(parse_document(source))
    assert "--- Today ---" in text
    assert "* Ana joined" in text
    assert "[10:01] Me: Yes, at eight. ✓✓ read" in text
    assert "> Me: Yes, at eight." in text
    assert "Ana: Great (🎉 2)" in text
    assert "--- 1 unread message ---" in text
    assert text.rstrip().endswith("Ana is typing...")


# -- refusals ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("extra", "pointer", "words"),
    [
        ({"me": "zoe"}, "/me", "not one of the `people`"),
        ({"style": "flat", "tails": "first"}, "/tails", "flat"),
        ({"colors": "mono", "scheme": "green"}, "/scheme", "mono"),
    ],
)
def test_document_refusals(extra: dict[str, Any], pointer: str, words: str) -> None:
    found = problems(document(**extra))
    assert any(p == pointer and words in m for p, m in found), found


@pytest.mark.parametrize(
    ("row", "pointer", "words"),
    [
        ({"from": "zoe", "text": "hi"}, "/messages/3/from", "not one of the `people`"),
        ({"from": "ana", "text": "hi", "status": "read"}, "/messages/3/status", "my own"),
        ({"from": "me", "text": "hi", "buttons": ["A"]}, "/messages/3/buttons", "quick replies"),
        ({"from": "ana", "text": "hi", "reply": 4}, "/messages/3/reply", "no earlier message"),
        ({"from": "ana", "text": " ".join(["w"] * 61)}, "/messages/3/text", "61 words"),
        (
            {"from": "ana", "text": "hi", "reactions": ["a", "b", "c", "d", "e"]},
            "/messages/3/reactions",
            "at most 4",
        ),
        ({"date": "Today", "time": "10:00"}, "/messages/3/time", "belongs to a message"),
        ({"date": "Today", "note": "x"}, "/messages/3", "a row is one of"),
        ({"from": "ana"}, "/messages/3/text", "needs its `text`"),
        ({"from": "ana", "deleted": True, "text": "x"}, "/messages/3/text", "deleted"),
        ({"unread": 0}, "/messages/3/unread", "1 or more"),
        ({"from": "ana", "text": "hi", "image": "a.png"}, "/messages/3/image", "no pictures"),
    ],
)
def test_row_refusals(row: dict[str, Any], pointer: str, words: str) -> None:
    source = document()
    source["messages"] = [*source["messages"], row]
    found = problems(source)
    assert any(p == pointer and words in m for p, m in found), found


def test_typing_is_last() -> None:
    source = document()
    source["messages"] = [{"typing": "ana"}, *source["messages"]]
    assert any(p == "/messages/0/typing" for p, _ in problems(source))


def test_an_app_name_is_refused_with_the_reason() -> None:
    found = problems(document(app="whatsapp"))
    assert any(p == "/app" and "family" in m for p, m in found), found


def test_the_budget() -> None:
    limits = dict(READABILITY_BUDGET["chat"])
    source = document()
    source["messages"] = [{"from": "ana", "text": "hi"}] * (limits["messages"] + 1)
    assert any(p.startswith("/messages/") and "at most" in m for p, m in problems(source))


def test_a_word_wider_than_the_column_is_a_fit_error_at_its_pointer() -> None:
    source = document(messages=[{"from": "ana", "text": "x" * 200}])
    with pytest.raises(FitError) as caught:
        scene(source)
    assert caught.value.pointer == "/messages/0/text"


def big_runs(drawn: Any) -> list[Any]:
    return [p for p in drawn.primitives if getattr(p, "size", None) and p.size > 20]


def test_a_lone_emoji_with_a_reply_or_a_failure_stays_in_a_bubble() -> None:
    plain = document(messages=[{"from": "me", "time": "10:01", "text": "👍", "status": "read"}])
    assert big_runs(scene(plain))
    for extra in ({"status": "failed"}, {"reply": 1}, {"forwarded": True}):
        mine = {"from": "me", "time": "10:01", "text": "👍", **extra}
        rows = [{"from": "ana", "text": "Hi"}, mine]
        assert not big_runs(scene(document(messages=rows))), extra
    no_time = document(messages=[{"from": "me", "text": "👍", "status": "read"}])
    assert not big_runs(scene(no_time))


def test_flat_respects_avatars_never() -> None:
    def circles(source: dict[str, Any]) -> int:
        drawn = scene(source).primitives
        return sum(1 for p in drawn if isinstance(p, Polygon) and len(p.points) == 24)

    assert circles(document(style="flat")) > circles(document(style="flat", avatars="never"))


def test_a_long_composer_label_is_refused_at_its_pointer() -> None:
    with pytest.raises(FitError) as caught:
        scene(document(composer="Type a very long placeholder that will never fit " * 3))
    assert caught.value.pointer == "/composer"


def test_reaction_pills_stay_inside_the_frame() -> None:
    rows = [{"from": "me", "time": "10:01", "text": "🎉", "reactions": ["🎉 9"] * 4}]
    drawn = scene(document(messages=rows, screen="narrow"))
    for p in drawn.primitives:
        for x, _ in getattr(p, "points", ()):
            assert -0.01 <= x <= drawn.width + 0.01


def test_transcript_checks_a_head_with_no_words() -> None:
    source = document(
        people=[{"id": "me", "name": "Me"}, {"id": "chris", "name": "Christopher"}],
        messages=[{"from": "chris", "text": "**"}],
    )
    with pytest.raises(FitError):
        render_text(parse_document(source), width=8)
