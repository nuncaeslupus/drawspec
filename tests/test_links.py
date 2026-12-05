"""`link` on an item: which values a document may carry, and where.

Contract: `arsenal/project/ROLES/spec.md` § A. Allowed: `https://`, `http://`,
relative paths and `#fragment`; anything else is refused at the field.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from drawspec.errors import DocumentError
from drawspec.links import link_refusal
from drawspec.schema import parse_document, validate_document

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


@pytest.mark.parametrize("kind", sorted(LINKED))
def test_check_every_linking_kind_accepts_and_points(kind: str) -> None:
    document, pointers = LINKED[kind]
    assert validate_document(document) == ()
    for pointer in pointers:
        broken = copy.deepcopy(document)
        _set(broken, pointer, "javascript:alert(1)")
        assert [violation.pointer for violation in validate_document(broken)] == [pointer]


@pytest.mark.parametrize(
    ("document", "pointer"),
    [
        (
            {
                "version": 1,
                "kind": "cycle",
                "nodes": [
                    {"id": "a", "text": "A"},
                    {"id": "b", "text": "B"},
                    {"id": "c", "text": "C", "link": "#c"},
                ],
                "edges": [
                    {"from": "a", "to": "b"},
                    {"from": "b", "to": "c"},
                    {"from": "c", "to": "a"},
                ],
            },
            "/nodes/2/link",
        ),
        (
            {
                "version": 1,
                "kind": "matrix",
                "cells": [
                    {"id": "a", "text": "A", "column": 0, "row": 0},
                    {"id": "b", "text": "B", "column": 1, "row": 0},
                ],
                "edges": [{"from": "a", "to": "b", "link": "#ab"}],
            },
            "/edges/0/link",
        ),
    ],
    ids=["cycle", "matrix"],
)
def test_check_kinds_sharing_the_tables_refuse_it(document: dict[str, Any], pointer: str) -> None:
    assert [violation.pointer for violation in validate_document(document)] == [pointer]


def test_check_other_kinds_do_not_take_the_field() -> None:
    document = {
        "version": 1,
        "kind": "pie",
        "parts": [{"text": "A", "amount": 1, "link": "#a"}, {"text": "B", "amount": 2}],
    }
    assert [violation.pointer for violation in validate_document(document)] == ["/parts/0/link"]
