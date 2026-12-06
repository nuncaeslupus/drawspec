"""`link` on an item: which values a document may carry, and where.

Contract: `arsenal/project/ROLES/spec.md` § A. Allowed: `https://`, `http://`,
relative paths and `#fragment`; anything else is refused at the field (R1). Each
element drawn for a linked item is wrapped in an `<a href>`, and nothing else
about the drawing changes (R2).
"""

from __future__ import annotations

import copy
import json
import pathlib
import re
from typing import Any, Final

import pytest

from drawspec.emit import check_embedding_safety, emit
from drawspec.errors import DocumentError, EmitError
from drawspec.links import link_refusal
from drawspec.render import render, render_text
from drawspec.scene import Item, Rect, Scene
from drawspec.schema import parse_document, validate_document
from drawspec.schema._checks import ENTRY_KEYS, ENTRY_LINK_KINDS
from drawspec.schema._constants import LINK_ARRAYS, LINK_KINDS
from drawspec.theme import load_theme

ALLOWED = [
    "https://example.org/a?b=c#d",
    "http://example.org",
    "HTTPS://example.org",
    "docs/guide.html",
    "../up/one.html",
    "/from/root",
    "#section-2",
    "page.html#part",
]
REFUSED = [
    "javascript:alert(1)",
    "JavaScript:alert(1)",
    "java\nscript:alert(1)",
    " javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "mailto:someone@example.org",
    "vbscript:x",
    "file:///etc/passwd",
    "//example.org/no-scheme",
    "\\\\example.org",
    "https:example.org",
    "https://",
    "has space.html",
    "",
]


def _flow(link: str) -> dict[str, Any]:
    return {
        "version": 1,
        "kind": "flow",
        "nodes": [{"id": "a", "text": "A", "link": link}, {"id": "b", "text": "B"}],
        "edges": [{"from": "a", "to": "b"}],
    }


#: One document per kind that draws links, each item carrying one, and the
#: pointer of every link in it.
LINKED: dict[str, tuple[dict[str, Any], list[str]]] = {
    "flow": (
        {
            "version": 1,
            "kind": "flow",
            "nodes": [
                {"id": "a", "text": "A", "link": "#a"},
                {"id": "b", "text": "B", "link": "b.html"},
            ],
            "edges": [{"from": "a", "to": "b", "link": "https://example.org/ab"}],
        },
        ["/nodes/0/link", "/nodes/1/link", "/edges/0/link"],
    ),
    "tree": (
        {
            "version": 1,
            "kind": "tree",
            "nodes": [
                {"id": "r", "text": "Root", "link": "#r"},
                {"id": "c", "text": "Child", "link": "#c"},
            ],
            "edges": [{"from": "r", "to": "c", "link": "#rc"}],
        },
        ["/nodes/0/link", "/nodes/1/link", "/edges/0/link"],
    ),
    "states": (
        {
            "version": 1,
            "kind": "states",
            "initial": "idle",
            "states": [
                {"id": "idle", "text": "Idle", "link": "#idle"},
                {"id": "busy", "text": "Busy", "link": "#busy"},
            ],
            "transitions": [{"from": "idle", "to": "busy", "event": "go", "link": "#go"}],
        },
        ["/states/0/link", "/states/1/link", "/transitions/0/link"],
    ),
    "lanes": (
        {
            "version": 1,
            "kind": "lanes",
            "nodes": [
                {"id": "a", "text": "Ask", "actor": "Customer", "link": "#a"},
                {"id": "b", "text": "Answer", "actor": "Support", "link": "#b"},
            ],
            "edges": [{"from": "a", "to": "b", "link": "#ab"}],
        },
        ["/nodes/0/link", "/nodes/1/link", "/edges/0/link"],
    ),
    "sequence": (
        {
            "version": 1,
            "kind": "sequence",
            "participants": [
                {"id": "c", "text": "Client", "link": "#client"},
                {"id": "s", "text": "Server", "link": "#server"},
            ],
            "messages": [
                {"from": "c", "to": "s", "text": "request", "link": "#request"},
                {"from": "s", "to": "c", "text": "response", "role": "weak"},
            ],
        },
        ["/participants/0/link", "/participants/1/link", "/messages/0/link"],
    ),
    "mindmap": (
        {
            "version": 1,
            "kind": "mindmap",
            "centre": "Topic",
            "branches": [
                {"text": "One", "link": "#one", "branches": [{"text": "Leaf", "link": "#leaf"}]},
                {"text": "Two", "link": "#two"},
            ],
        },
        ["/branches/0/link", "/branches/0/branches/0/link", "/branches/1/link"],
    ),
    "entities": (
        {
            "version": 1,
            "kind": "entities",
            "entities": [
                {"id": "u", "text": "User", "link": "#user"},
                {"id": "o", "text": "Order", "link": "#order"},
            ],
            "edges": [{"from": "u", "to": "o", "label": "places", "link": "#places"}],
        },
        ["/entities/0/link", "/entities/1/link", "/edges/0/link"],
    ),
}


def _set(document: dict[str, Any], pointer: str, value: str) -> None:
    *path, last = pointer.strip("/").split("/")
    target: Any = document
    for part in path:
        target = target[int(part)] if isinstance(target, list) else target[part]
    target[last] = value


@pytest.mark.parametrize("link", ALLOWED)
def test_check_allows(link: str) -> None:
    assert link_refusal(link) == ""
    assert validate_document(_flow(link)) == ()


@pytest.mark.parametrize("link", REFUSED)
def test_check_refuses_at_the_field(link: str) -> None:
    assert link_refusal(link)
    violations = validate_document(_flow(link))
    assert [violation.pointer for violation in violations] == ["/nodes/0/link"]


def test_check_javascript_is_a_document_error_with_its_pointer() -> None:
    with pytest.raises(DocumentError) as raised:
        parse_document(_flow("javascript:alert(1)"))
    assert [violation.pointer for violation in raised.value.violations] == ["/nodes/0/link"]


#: The kinds that took `link` with interactive mode: a reference of each, with a
#: link on the first entry of every array that takes one.
GRAPH_LINKED: Final = {
    "cycle": ("nodes", "edges"),
    "automaton": ("states",),
    "argument": ("points",),
    "sankey": ("nodes", "flows"),
    "usecase": ("actors", "usecases", "edges"),
    "wardley": ("anchors", "components"),
    "pert": ("activities",),
    "network": ("networks", "hosts"),
    "familytree": ("people",),
}
for _kind, _arrays in GRAPH_LINKED.items():
    _path = sorted(
        (pathlib.Path(__file__).parent.parent / "docs" / "reference").glob(f"{_kind}-*.json")
    )[0]
    _document = json.loads(_path.read_text(encoding="utf-8"))
    for _array in _arrays:
        _document[_array][0]["link"] = f"#{_array}"
    LINKED[_kind] = (_document, [f"/{_array}/0/link" for _array in _arrays])


@pytest.mark.parametrize("kind", sorted(LINKED))
def test_check_every_linking_kind_accepts_and_points(kind: str) -> None:
    document, pointers = LINKED[kind]
    assert validate_document(document) == ()
    for pointer in pointers:
        broken = copy.deepcopy(document)
        _set(broken, pointer, "javascript:alert(1)")
        assert [violation.pointer for violation in validate_document(broken)] == [pointer]


def test_check_matrix_edges_take_a_link() -> None:
    # A matrix's relations are items now (ITEMS spec), so an edge's link is drawn.
    document = {
        "version": 1,
        "kind": "matrix",
        "cells": [
            {"id": "a", "text": "A", "column": 0, "row": 0},
            {"id": "b", "text": "B", "column": 1, "row": 0},
        ],
        "edges": [{"from": "a", "to": "b", "link": "#ab"}],
    }
    assert validate_document(document) == ()
    assert '<a href="#ab">' in render(document)


def test_check_other_kinds_do_not_take_the_field() -> None:
    document = {
        "version": 1,
        "kind": "pie",
        "parts": [{"text": "A", "amount": 1, "link": "#a"}, {"text": "B", "amount": 2}],
    }
    assert [violation.pointer for violation in validate_document(document)] == ["/parts/0/link"]


# ---------------------------------------------------------------------------
# R2: emitted as `<a href>` around each element drawn for the item
# ---------------------------------------------------------------------------

REFERENCE = pathlib.Path(__file__).parent.parent / "docs" / "reference"
ANCHOR = re.compile(r'<a href="[^"]*">|</a>')
TAGGED = re.compile(r'(<a href="([^"]*)">)?<[a-z]+ data-ds-item="([^"]*)"')


def _linked_everywhere(document: dict[str, Any]) -> dict[str, Any]:
    """`document` with a `link` on every item that may carry one."""
    linked = copy.deepcopy(document)

    def walk(entries: list[Any]) -> None:
        for index, entry in enumerate(entries):
            entry["link"] = f"#item-{index}"
            walk(entry.get("branches", []))
            walk(entry.get("children", []))

    kind = document.get("kind")
    if kind in ENTRY_LINK_KINDS:
        arrays = [name for owner, name in ENTRY_KEYS if owner == kind]
        arrays += {"gantt": ["tasks"], "railroad": ["rules"], "matrix": ["edges"]}.get(kind, [])
        for name in arrays:
            walk(linked.get(name, []))
        if kind == "sunburst":
            walk(linked.get("nodes", []))
        for category in linked.get("categories", []) if kind == "fishbone" else []:
            walk(category.get("causes", []))
        return linked

    for name in LINK_ARRAYS:
        if name == "transitions" and document.get("kind") == "automaton":
            continue  # an automaton links its states; an arc may carry several moves
        if name != "branches":
            walk(linked.get(name, []))
    walk(linked.get("branches", []))
    return linked


def _without_links(document: dict[str, Any]) -> dict[str, Any]:
    stripped: dict[str, Any] = json.loads(re.sub(r', "link": "[^"]*"', "", json.dumps(document)))
    return stripped


def _scene() -> Scene:
    rect = Rect("step", x=0.0, y=0.0, width=40.0, height=20.0, item=Item.node("a"))
    return Scene(width=60.0, height=30.0, primitives=(rect,))


@pytest.mark.parametrize("kind", sorted(LINKED))
def test_emit_one_anchor_per_linked_element(kind: str) -> None:
    document, _ = LINKED[kind]
    links = dict(parse_document(document).links)
    svg = render(document, items=True)
    tagged = TAGGED.findall(svg)
    assert tagged
    for anchor, href, key in tagged:
        if key in links:
            assert href == links[key], key
        else:
            assert not anchor, key
    assert svg.count("<a ") == sum(1 for _, _, key in tagged if key in links)
    assert {key for anchor, _, key in tagged if anchor} == set(links)
    assert check_embedding_safety(svg, load_theme(None)) == ()


def _references(*kinds: str) -> list[pathlib.Path]:
    return [
        path
        for path in sorted(REFERENCE.glob("*.json"))
        if json.loads(path.read_text(encoding="utf-8")).get("kind") in kinds
    ]


@pytest.mark.parametrize("path", _references(*LINK_KINDS), ids=lambda path: path.stem)
def test_emit_links_add_only_anchors(path: pathlib.Path) -> None:
    # Every item of a reference linked: the drawing, ids included, is the same
    # once the anchors are taken out, in the default SVG and with items. A reference
    # that already has links (flow-incident) is compared without them.
    document = _without_links(json.loads(path.read_text(encoding="utf-8")))
    linked = _linked_everywhere(document)
    for items in (False, True):
        plain = render(document, items=items)
        assert "<a " not in plain
        svg = render(linked, items=items)
        assert "<a " in svg
        assert ANCHOR.sub("", svg) == plain


def test_emit_default_unchanged_without_links() -> None:
    plain = emit(_scene())
    assert "<a " not in plain
    assert emit(_scene(), links={}) == plain
    assert emit(_scene(), links={"node:b": "#b"}) == plain


def test_emit_escapes_the_href() -> None:
    svg = render(_flow('page.html?a=1&b=<2>"'))
    assert '<a href="page.html?a=1&amp;b=&lt;2&gt;&quot;">' in svg
    assert check_embedding_safety(svg, load_theme(None)) == ()


def test_emit_javascript_refused() -> None:
    with pytest.raises(DocumentError):
        render(_flow("javascript:alert(1)"))
    with pytest.raises(EmitError, match="javascript"):
        emit(_scene(), links={"node:a": "javascript:alert(1)"})


@pytest.mark.parametrize(
    ("svg", "rule"),
    [
        ('<svg><a href="javascript:alert(1)"><rect/></a></svg>', "safe-links"),
        ('<svg><a href="data:text/html,x"><rect/></a></svg>', "safe-links"),
        ('<svg><a href="https://example.org" target="_blank"><rect/></a></svg>', ""),
        ('<svg><image href="https://example.org/a.png"/></svg>', ""),
        ('<svg><use xlink:href="https://example.org/a.svg#x"/></svg>', ""),
    ],
)
def test_emit_safety_still_refuses_other_references(svg: str, rule: str) -> None:
    rules = {violation.rule for violation in check_embedding_safety(svg, load_theme(None))}
    assert (rule or "no-external-reference") in rules


def test_emit_safety_passes_links_in_both_profiles_and_variants() -> None:
    document, _ = LINKED["flow"]
    theme = load_theme(None)
    for profile in ("inline", "standalone"):
        svg = render(document, profile=profile)
        assert svg.count("<a ") == 6
        assert check_embedding_safety(svg, theme, profile) == ()
    assert render(document, variants={"dark": "default"}).count("<a ") == 6


@pytest.mark.parametrize("kind", ["flow", "tree", "states", "lanes", "sequence"])
def test_text_form_writes_the_url_after_the_words(kind: str) -> None:
    document, _ = LINKED[kind]
    text = render_text(parse_document(document))
    for _, link in parse_document(document).links:
        assert f"<{link}>" in text
    assert "<#" not in render_text(parse_document(_without_links(document)))


#: Where the list and structured kinds take a `link` (ITEMS spec § 3, ★): the
#: array, the entry's path inside it, and the key its elements are tagged with.
ENTRY_LINKS = {
    "stack": ("items", (0,), "item:{id}"),
    "columns": ("items", (0,), "item:{id}"),
    "timeline": ("items", (0,), "item:{id}"),
    "matrix": ("cells", (0,), "cell:{id}"),
    "coverage": ("cells", (0,), "cell:{id}"),
    "pyramid": ("levels", (0,), "level:0"),
    "rings": ("rings", (0,), "ring:0"),
    "funnel": ("stages", (0,), "stage:0"),
    "journey": ("stages", (0,), "stage:0"),
    "quadrant": ("positions", (0,), "position:0"),
    "scatter": ("positions", (0,), "position:0"),
    "board": ("cards", (0,), "card:0"),
    "meter": ("meters", (0,), "meter:0"),
    "rag": ("rows", (0,), "row:0"),
    "packet": ("fields", (0,), "field:0"),
    "gantt": ("tasks", (0,), "task:{id}"),
    "railroad": ("rules", (0,), "rule:{name}"),
    "fishbone": ("categories", (0, "causes", 0), "cause:0.0"),
    "sunburst": ("nodes", (0, "children", 0), "node:0.0"),
}


@pytest.mark.parametrize("kind", sorted(ENTRY_LINKS))
def test_entry_kinds_draw_their_links(kind: str) -> None:
    path = next(
        p
        for p in sorted(REFERENCE.glob(f"{kind}-*.json"))
        if json.loads(p.read_text("utf-8")).get("kind") == kind
    )
    document = json.loads(path.read_text("utf-8"))
    array, steps, pattern = ENTRY_LINKS[kind]
    entry = document[array]
    for step in steps:
        entry = entry[step]
    entry["link"] = "#there"
    index = steps[0]
    key = pattern.format(id=entry.get("id") or index, name=entry.get("name", ""))
    plain, tagged = render(document), render(document, items=True)
    assert plain.count('<a href="#there">') >= 1
    assert re.search(rf'<a href="#there"><[a-z]+ data-ds-item="{re.escape(key)}"', tagged), key
