"""The sketch settings: where they come from, which wins, and that off is off."""

from __future__ import annotations

import re

import pytest

from drawspec import render
from drawspec.errors import DocumentError, ThemeError
from drawspec.render import sketch_config, sketched, with_sketch
from drawspec.schema import parse_document
from drawspec.theme import SketchStyle, load_theme

FLOW = {
    "version": 1,
    "kind": "flow",
    "nodes": [{"id": "a", "text": "Start"}, {"id": "b", "text": "End"}],
    "edges": [{"from": "a", "to": "b"}],
}


def _seed(svg: str) -> int | None:
    found = re.search(r'data-ds-seed="(\d+)"', svg)
    return int(found.group(1)) if found else None


def test_sketch_config_out_of_range_raises_theme_error() -> None:
    with pytest.raises(ThemeError, match=r"\[sketch\] roughness"):
        load_theme({"version": 1, "sketch": {"roughness": 3}})


@pytest.mark.parametrize(
    ("key", "value"),
    [("line", "pencil"), ("fill", "zigzag"), ("repass", 1.5), ("hachure_gap", 0), ("on", 1)],
)
def test_sketch_theme_keys_are_checked(key: str, value: object) -> None:
    with pytest.raises(ThemeError, match=rf"\[sketch\] {key}"):
        load_theme({"version": 1, "sketch": {key: value}})


def test_sketch_unknown_theme_key_is_refused() -> None:
    with pytest.raises(ThemeError, match="seed"):
        load_theme({"version": 1, "sketch": {"seed": 3}})


def test_sketch_off_by_default_and_svg_unchanged() -> None:
    assert load_theme().sketch == SketchStyle()
    assert not load_theme().sketch.on
    svg = render(FLOW)
    assert _seed(svg) is None
    assert render({**FLOW, "sketch": False}) == svg


def test_sketch_precedence_cli_over_document_over_theme() -> None:
    theme = load_theme({"version": 1, "sketch": {"roughness": 1.2}})
    document = parse_document({**FLOW, "sketch": {"seed": 7}})
    drawn = sketched(theme, document)
    assert drawn.sketch.on  # the document over the theme
    config = sketch_config(drawn, document)
    assert config is not None and config.seed == 7
    cli = with_sketch(document, None, 9)
    config = sketch_config(sketched(theme, cli), cli)
    assert config is not None and config.seed == 9  # the CLI seed wins
    assert config.style.roughness == 1.2


def test_sketch_document_off_beats_theme_on() -> None:
    theme = load_theme({"version": 1, "sketch": {"on": True}})
    document = parse_document({**FLOW, "sketch": False})
    assert sketch_config(sketched(theme, document), document) is None


def test_bare_seed_leaves_on_to_the_theme() -> None:
    document = with_sketch(parse_document(FLOW), None, 4)
    assert sketch_config(sketched(load_theme(), document), document) is None


def test_seed_is_reported_and_fresh_without_one() -> None:
    assert _seed(render({**FLOW, "sketch": {"seed": 42}})) == 42
    seeds = {_seed(render({**FLOW, "sketch": True})) for _ in range(4)}
    assert None not in seeds and len(seeds) > 1


@pytest.mark.parametrize(
    ("sketch", "pointer"),
    [
        ({"roughness": 1}, "/sketch/roughness"),
        ({"seed": -1}, "/sketch/seed"),
        ({"on": "yes"}, "/sketch/on"),
        ({"colour": "red"}, "/sketch/colour"),
        ("yes", "/sketch"),
    ],
)
def test_document_sketch_is_validated(sketch: object, pointer: str) -> None:
    with pytest.raises(DocumentError) as raised:
        parse_document({**FLOW, "sketch": sketch})
    assert [v.pointer for v in raised.value.violations] == [pointer]


def test_variant_with_another_sketch_is_refused() -> None:
    with pytest.raises(ThemeError, match="variant 'dark'"):
        render(FLOW, variants={"dark": {"version": 1, "sketch": {"on": True}}})  # type: ignore[dict-item]
