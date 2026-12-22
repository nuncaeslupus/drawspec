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
from xml.etree import ElementTree

import pytest

from drawspec.emit import check_embedding_safety, emit
from drawspec.errors import EmitError
from drawspec.render import render
from drawspec.scene import Item, Path, Rect, Scene, TextRun
from drawspec.schema import validate_document
from drawspec.theme import load_theme

SVG = "{http://www.w3.org/2000/svg}"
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
    """`svg` without its `<g data-id>` wrappers, each removed with its own `</g>`.

    The SVG must parse and every group must close, so a stray `</g>` fails here
    rather than vanishing.
    """
    ElementTree.fromstring(svg)
    out: list[str] = []
    stack: list[bool] = []
    last = 0
    for tag in re.finditer(r"<g\b[^>]*>|</g>", svg):
        out.append(svg[last : tag.start()])
        last = tag.end()
        if tag.group() == "</g>":
            assert stack, "unbalanced </g>"
            if not stack.pop():
                out.append(tag.group())
        else:
            wrapper = tag.group().startswith('<g data-id="')
            stack.append(wrapper)
            if not wrapper:
                out.append(tag.group())
    assert not stack, "unclosed <g>"
    out.append(svg[last:])
    return "".join(out)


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
    pointer = Rect(
        "step", x=0.0, y=0.0, width=40.0, height=20.0, item=Item.node("/centre", written=False)
    )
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


def test_a_whitespace_id_survives_parsing() -> None:
    rects = tuple(
        Rect("step", x=0.0, y=0.0, width=40.0, height=20.0, item=Item.node(node_id))
        for node_id in ("a\tb", "a\nb", "a b")
    )
    root = ElementTree.fromstring(emit(Scene(width=40.0, height=20.0, primitives=rects)))
    groups = [g.get("data-id") for g in root.iter("{http://www.w3.org/2000/svg}g")]
    assert [g for g in groups if g] == ["a\tb", "a\nb", "a b"]


def test_an_unnamed_barmodel_part_does_not_borrow_a_named_ones_id() -> None:
    document = {
        "version": 1,
        "kind": "barmodel",
        "bars": [{"parts": [{"id": "0.1", "amount": 1}, {"amount": 1}]}],
    }
    groups = re.findall(r'<g data-id="0.1">(.*?)</g>', render(document))
    assert sum(group.count("<polygon") for group in groups) == 1


def test_a_gantt_dependency_is_grouped_by_its_tasks() -> None:
    document = {
        "version": 1,
        "kind": "gantt",
        "axis": {"label": "Week", "min": 0, "max": 4},
        "tasks": [
            {"id": "a", "text": "A", "start": 0, "end": 2},
            {"id": "b", "text": "B", "start": 2, "end": 4},
        ],
        "edges": [{"from": "a", "to": "b"}],
    }
    assert "a->b" in _ids(render(document))


def test_a_link_split_by_a_tab_is_refused() -> None:
    rect = Rect("step", x=0.0, y=0.0, width=40.0, height=20.0, item=Item.node("a"))
    scene = Scene(width=40.0, height=20.0, primitives=(rect,))
    with pytest.raises(EmitError):
        emit(scene, links={"node:a": "java\tscript:alert(1)"})


def test_the_safety_check_decodes_numeric_references_in_links() -> None:
    link = '<a href="java&#9;script:alert(1)"><rect/></a>'
    svg = f'<svg xmlns="http://www.w3.org/2000/svg">{link}</svg>'
    assert any(v.rule == "safe-links" for v in check_embedding_safety(svg, load_theme(), "inline"))


def test_a_gantt_dependency_keeps_a_task_id_that_starts_with_a_slash() -> None:
    document = {
        "version": 1,
        "kind": "gantt",
        "axis": {"label": "Week", "min": 0, "max": 4},
        "tasks": [
            {"id": "/a", "text": "A", "start": 0, "end": 2},
            {"id": "b", "text": "B", "start": 2, "end": 4},
        ],
        "edges": [{"from": "/a", "to": "b"}],
    }
    assert "/a->b" in _ids(render(document))


SEQUENCE: dict[str, Any] = {
    "version": 1,
    "kind": "sequence",
    "participants": [{"id": "/a", "text": "A"}, {"id": "b", "text": "B"}],
    "messages": [{"from": "/a", "to": "b", "text": "hi"}],
}


def test_a_sequence_participant_that_starts_with_a_slash_keeps_its_id() -> None:
    ids = _ids(render(SEQUENCE))
    assert "/a" in ids
    assert "/a->b" in ids


def test_a_message_may_not_take_a_participants_id() -> None:
    document = {
        **SEQUENCE,
        "messages": [{"from": "/a", "to": "b", "text": "hi", "id": "b"}],
        "fragments": [{"operator": "opt", "from": "b", "to": "b", "text": "maybe"}],
    }
    messages = [str(violation) for violation in validate_document(document)]
    assert sum("already the id of a participant" in message for message in messages) == 1
    assert not any("not the id of any message" in message for message in messages)


def test_a_named_bar_encloses_its_parts() -> None:
    document = {
        "version": 1,
        "kind": "barmodel",
        "bars": [{"id": "red", "parts": [{"id": "one", "amount": 1}, {"amount": 1}]}],
    }
    svg = render(document)
    root = ElementTree.fromstring(svg)
    bars = [g for g in root.iter(f"{SVG}g") if g.get("data-id") == "red"]
    polygons = [p for bar in bars for p in bar.iter(f"{SVG}polygon")]
    assert len(polygons) == 2
    assert any(g.get("data-id") == "one" for bar in bars for g in bar.iter(f"{SVG}g"))


def test_a_written_message_id_keeps_its_name_over_a_derived_one() -> None:
    document = {
        **SEQUENCE,
        "messages": [
            {"from": "/a", "to": "b", "text": "first"},
            {"from": "b", "to": "/a", "text": "named", "id": "/a->b"},
        ],
    }
    svg = render(document)
    named = "".join(re.findall(r'<g data-id="/a-&gt;b">(.*?)</g>', svg))
    assert "named" in named
    assert "first" not in named
    assert "/a->b#2" in _ids(svg)


def test_a_network_id_that_starts_with_a_slash_keeps_its_groups() -> None:
    document = {
        "version": 1,
        "kind": "network",
        "networks": [{"id": "/bus"}],
        "hosts": [{"id": "h", "networks": [{"network": "/bus"}]}],
    }
    ids = _ids(render(document))
    assert "/bus" in ids
    assert "h->/bus" in ids


def test_a_gitgraph_step_without_an_id_still_gets_no_group() -> None:
    document = {
        "version": 1,
        "kind": "gitgraph",
        "branches": [{"name": "main"}],
        "steps": [{"on": "main", "text": "first"}, {"on": "main", "text": "second", "id": "two"}],
    }
    ids = _ids(render(document))
    assert "two" in ids
    assert not any(each.startswith("/") for each in ids)


def test_a_gitgraph_step_id_that_starts_with_a_slash_keeps_its_name() -> None:
    document = {
        "version": 1,
        "kind": "gitgraph",
        "branches": [{"name": "main"}],
        "direction": "down",
        "steps": [
            {"on": "main", "text": "first", "id": "/x"},
            {"on": "main", "text": "2nd", "id": "y"},
        ],
    }
    ids = _ids(render(document))
    assert "/x" in ids
    assert "/x->y" in ids
    assert not any(each.startswith("/steps") for each in ids)
