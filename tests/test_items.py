"""Item attributes: opt-in `data-ds-*` on elements drawn for a node or an edge.

Contract: `arsenal/project/INTERACT/spec.md` § 5. Without the switch the SVG is
the same bytes whether or not primitives carry an item.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest

from drawspec.browser import handle
from drawspec.emit import emit
from drawspec.render import render
from drawspec.scene import Item, Path, Rect, Scene, TextRun

NODE = Item.node('a"<b')
EDGE = Item.edge(0, 'a"<b', "c")


def _scene(*, tagged: bool) -> Scene:
    primitives = (
        Rect("step", x=20.0, y=20.0, width=120.0, height=40.0),
        TextRun("step", x=80.0, y=45.0, text="A"),
        Path("flow", points=((80.0, 60.0), (80.0, 90.0))),
        Rect("step", x=20.0, y=90.0, width=120.0, height=40.0),
    )
    if tagged:
        primitives = (
            replace(primitives[0], item=NODE),
            replace(primitives[1], item=NODE),
            replace(primitives[2], item=EDGE),
            primitives[3],
        )
    return Scene(width=200.0, height=150.0, primitives=primitives)


def test_item_attributes_only_when_asked() -> None:
    plain = emit(_scene(tagged=True))
    tagged = emit(_scene(tagged=True), items=True)
    assert "data-ds-" not in plain
    assert tagged.count('data-ds-item="node:a&quot;&lt;b"') == 2
    assert '<path data-ds-item="edge:0" data-ds-from="a&quot;&lt;b" data-ds-to="c"' in tagged
    assert tagged.count("data-ds-item=") == 3  # the untagged rect carries nothing
    assert re.sub(r' data-ds-[a-z]+="[^"]*"', "", tagged) == plain


def test_default_svg_unchanged_by_item_field() -> None:
    # Same bytes, ids included: the item takes no part in the id digest.
    assert emit(_scene(tagged=True)) == emit(_scene(tagged=False))
    assert emit(_scene(tagged=False), items=True) == emit(_scene(tagged=False))


def test_handle_items_flag() -> None:
    doc = {"version": 1, "kind": "flow", "nodes": [{"id": "a", "text": "A"}]}
    response = json.loads(handle(json.dumps({"document": doc, "items": True})))
    assert response["svg"] == render(doc, items=True)
    refused = json.loads(handle(json.dumps({"document": doc, "items": "yes"})))
    assert refused["error"]["type"] == "RequestError"


@pytest.mark.parametrize("node_id", ["report.ttf", "url(#external)", "currentColor"])
def test_item_ids_are_not_markup_to_the_safety_check(node_id: str) -> None:
    # An id is the author's data: one that looks like a font, a reference or a
    # colour must not fail the embedding-safety check, in either profile.
    rect = Rect("step", x=0.0, y=0.0, width=40.0, height=20.0, item=Item.node(node_id))
    scene = Scene(width=40.0, height=20.0, primitives=(rect,))
    for profile in ("inline", "standalone"):
        assert "data-ds-item=" in emit(scene, profile=profile, items=True)
