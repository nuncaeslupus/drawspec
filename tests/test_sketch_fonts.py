"""A standalone sketch carries its hand faces; nothing else carries a font."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from drawspec import render
from drawspec.emit import check_embedding_safety
from drawspec.theme import load_theme

REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "reference"
DOC = {
    "version": 1,
    "kind": "flow",
    "theme": "sketch",
    "sketch": {"seed": 1},
    "nodes": [{"id": "a", "text": "Hello **world**"}, {"id": "b", "text": "`code`"}],
    "edges": [{"from": "a", "to": "b"}],
}


def test_standalone_sketch_embeds_font_face() -> None:
    svg = render(DOC, profile="standalone")
    assert svg.count("@font-face") == 3  # Shantell regular and bold, Comic Mono
    assert "data:font/ttf;base64," in svg
    assert render(DOC, profile="standalone") == svg  # the subset is deterministic


def test_inline_sketch_has_no_font_face() -> None:
    assert "@font-face" not in render(DOC)
    assert "@font-face" not in render(
        {**DOC, "theme": "default", "sketch": False}, profile="standalone"
    )


def test_safety_refuses_any_other_font_face() -> None:
    svg = render(DOC, profile="standalone")
    theme = load_theme("sketch")
    assert check_embedding_safety(svg, theme, "standalone") == ()
    assert check_embedding_safety(svg, theme, "inline")  # never allowed inline
    forged = svg.replace("font-family:'Comic Mono'", "font-family:'Evil'")
    assert check_embedding_safety(forged, theme, "standalone")
    twice = svg.replace(
        "</defs>", "</defs>" + svg[svg.index("<style>") : svg.index("</style>") + 8], 1
    )
    if twice != svg:
        assert check_embedding_safety(twice, theme, "standalone")


SAMPLE = sorted(REFERENCE.glob("*.json"))[::12]


@pytest.mark.parametrize("path", SAMPLE, ids=lambda p: p.stem)
def test_inline_embedding_violations_zero(path: Path) -> None:
    """Gate `inline_embedding_violations == 0`: sketched, in both profiles."""
    document = {**json.loads(path.read_text(encoding="utf-8")), "sketch": {"seed": 0}}
    inline = render(document)
    assert "@font-face" not in inline
    render(document, profile="standalone")  # emit raises on any violation


def test_page_copies_of_the_hand_faces_match_the_package() -> None:
    """docs/fonts/hand serves the faces to the playground and the gallery."""
    from drawspec.text.fontlib import HAND_FONTS_DIR

    page = Path(__file__).resolve().parents[1] / "docs" / "fonts" / "hand"
    for font in [*HAND_FONTS_DIR.glob("*.ttf"), HAND_FONTS_DIR.parent / "math.ttf"]:
        assert (page / font.name).read_bytes() == font.read_bytes(), font.name
