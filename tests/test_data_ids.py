"""Output ids: every element drawn for a node or an edge sits in a `<g data-id>`.

Always on, unlike `--items`: another tool reveals or targets a diagram's parts
by these ids. The groups only wrap; stripping them gives back the drawing as it
was, in the same paint order.
"""

from __future__ import annotations

import re
from dataclasses import replace
from html import unescape
from typing import Any

import pytest

from drawspec.emit import check_embedding_safety, emit
from drawspec.render import render
from drawspec.scene import Item, Path, Rect, Scene, TextRun
from drawspec.theme import load_theme

GROUP = re.compile(r'<g data-id="([^"]*)">')

FLOW: dict[str, Any] = {
    "version": 1,
    "kind": "flow",
    "nodes": [
        {"id": "start", "text": "Start"},
        {"id": "check", "text": "Check"},
        {"id": "done", "text": "Done"},
    ],
    "edges": [
        {"from": "start", "to": "check"},
        {"from": "check", "to": "done"},
        {"from": "start", "to": "done"},
    ],
}


def _ids(svg: str) -> list[str]:
    return [unescape(value) for value in GROUP.findall(svg)]


def _ungrouped(svg: str) -> str:
    return re.sub(r'<g data-id="[^"]*">', "", svg).replace("</g>", "")


def test_every_node_and_edge_of_a_flow_has_exactly_one_group() -> None:
    ids = _ids(render(FLOW))
    wanted = [node["id"] for node in FLOW["nodes"]]
    wanted += [f"{edge['from']}->{edge['to']}" for edge in FLOW["edges"]]
    assert sorted(ids) == sorted(wanted)


def test_a_group_holds_the_node_shape_and_its_text() -> None:
    svg = render(FLOW)
    body = re.search(r'<g data-id="check">(.*?)</g>', svg)
    assert body is not None
    assert "<rect" in body.group(1)
    assert "Check" in body.group(1)


def test_an_edge_label_over_the_nodes_keeps_its_place_and_its_id() -> None:
    # A label is painted after the nodes so none hides it: it gets a second group
    # with its edge's id rather than moving under them.
    labelled = {**FLOW, "edges": [{**FLOW["edges"][0], "label": "go"}, *FLOW["edges"][1:]]}
    ids = _ids(render(labelled))
    assert ids.count("start->check") == 2
    assert ids[-1] == "start->check"


def test_parallel_edges_get_distinct_ids() -> None:
    document = {**FLOW, "edges": [*FLOW["edges"], {"from": "start", "to": "check"}]}
    ids = _ids(render(document))
    assert "start->check" in ids
    assert "start->check#2" in ids


def test_groups_change_nothing_but_the_grouping() -> None:
    node = Item.node("a")
    scene = Scene(
        width=200.0,
        height=150.0,
        primitives=(
            Rect("step", x=20.0, y=20.0, width=120.0, height=40.0, item=node),
            TextRun("step", x=80.0, y=45.0, text="A", item=node),
            Path("flow", points=((80.0, 60.0), (80.0, 90.0)), item=Item.edge(0, "a", "b")),
            Rect("step", x=20.0, y=90.0, width=120.0, height=40.0),
        ),
    )
    bare = Scene(
        width=scene.width,
        height=scene.height,
        primitives=tuple(replace(primitive, item=None) for primitive in scene.primitives),
    )
    assert _ids(emit(scene)) == ["a", "a->b"]
    assert _ungrouped(emit(scene)) == emit(bare)


@pytest.mark.parametrize(
    "node_id", ['a"<b', "x&y", 'url(#external)" onload="alert(1)', "report.ttf"]
)
def test_ids_are_escaped_and_pass_the_safety_check(node_id: str) -> None:
    rect = Rect("step", x=0.0, y=0.0, width=40.0, height=20.0, item=Item.node(node_id))
    scene = Scene(width=40.0, height=20.0, primitives=(rect,))
    for profile in ("inline", "standalone"):
        svg = emit(scene, profile=profile)
        assert _ids(svg) == [node_id]
        assert ' onload="' not in svg
        assert check_embedding_safety(svg, load_theme(), profile) == ()


def test_an_item_known_only_by_position_gets_no_id() -> None:
    rect = Rect("step", x=0.0, y=0.0, width=40.0, height=20.0, item=Item.entry("row", 0))
    pointer = Rect("step", x=0.0, y=0.0, width=40.0, height=20.0, item=Item.node("/centre"))
    scene = Scene(width=40.0, height=20.0, primitives=(rect, pointer))
    assert "data-id" not in emit(scene)


def test_a_sequence_message_with_its_own_id_uses_it() -> None:
    document = {
        "version": 1,
        "kind": "sequence",
        "participants": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
        "messages": [{"from": "a", "to": "b", "text": "hi", "id": "hello"}],
    }
    ids = _ids(render(document))
    assert "hello" in ids
    assert "a->b" not in ids


def test_a_sketch_keeps_the_ids() -> None:
    svg = render({**FLOW, "sketch": {"seed": 3}})
    assert set(_ids(svg)) == {
        "start",
        "check",
        "done",
        "start->check",
        "check->done",
        "start->done",
    }
