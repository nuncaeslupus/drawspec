"""Item attributes: opt-in `data-ds-*` on elements drawn for a node or an edge.

Contract: `arsenal/project/INTERACT/spec.md` § 5. Without the switch the SVG is
the same bytes whether or not primitives carry an item, but for the always-on
`<g data-id>` groups (`tests/test_data_ids.py`).
"""

from __future__ import annotations

import html
import json
import pathlib
import re
from dataclasses import replace
from typing import Any

import pytest

from drawspec.browser import handle
from drawspec.emit import emit
from drawspec.render import render
from drawspec.scene import Item, Path, Rect, Scene, TextRun

REFERENCE = pathlib.Path(__file__).parent.parent / "docs" / "reference"
#: An item key and, for an edge, its ends; html-escaped values are compared raw,
#: which is exact for the reference documents (their ids need no escaping).
TAG = re.compile(r'data-ds-item="([^"]*)"(?: data-ds-from="([^"]*)" data-ds-to="([^"]*)")?')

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
    # Same bytes but for the `<g data-id>` groups, ids included: the item takes
    # no part in the id digest.
    grouped = re.sub(r'<g data-id="[^"]*">', "", emit(_scene(tagged=True))).replace("</g>", "")
    assert grouped == emit(_scene(tagged=False))
    assert emit(_scene(tagged=False), items=True) == emit(_scene(tagged=False))


def test_handle_items_flag() -> None:
    doc = {"version": 1, "kind": "flow", "nodes": [{"id": "a", "text": "A"}]}
    response = json.loads(handle(json.dumps({"document": doc, "items": True})))
    assert response["svg"] == render(doc, items=True)
    refused = json.loads(handle(json.dumps({"document": doc, "items": "yes"})))
    assert refused["error"]["type"] == "RequestError"


def _references(*kinds: str) -> list[pathlib.Path]:
    return [
        path
        for path in sorted(REFERENCE.glob("*.json"))
        if json.loads(path.read_text(encoding="utf-8")).get("kind") in kinds
    ]


def _untagged(document: Any) -> set[str]:
    """Every node and edge of `document` that `--items` left without its tag."""
    svg = render(document, items=True)
    found = {(key, source, target) for key, source, target in TAG.findall(svg)}
    nodes = (
        document.get("nodes")
        or document.get("states")
        or document.get("entities")
        or document.get("participants")
        or ()
    )
    edges = document.get("edges") or document.get("transitions") or document.get("messages") or ()
    if document.get("style") == "bracket":
        # A bare junction is only its line, which is the edge into it: the edge's
        # `to` names it, and it has nothing else to carry its own tag.
        inner = {edge["to"] for edge in edges}
        nodes = [node for node in nodes if node["id"] not in inner or node.get("text", "").strip()]
    wanted = {(f"node:{node['id']}", "", "") for node in nodes}
    wanted |= {(f"edge:{i}", edge["from"], edge["to"]) for i, edge in enumerate(edges)}
    return {key for key, _, _ in wanted - found}


def _pointers(branches: list[Any], at: str = "") -> list[str]:
    """The JSON pointer of every branch under `at`, depth first."""
    found = []
    for index, branch in enumerate(branches):
        pointer = f"{at}/branches/{index}"
        found += [pointer, *_pointers(branch.get("branches", []), pointer)]
    return found


def _untagged_mindmap(document: Any) -> set[str]:
    """As `_untagged`, for a mindmap: its items are keyed by JSON pointer."""
    found = {key for key, _, _ in TAG.findall(render(document, items=True))}
    wanted = {f"node:{pointer}" for pointer in ["/centre", *_pointers(document["branches"])]}
    return wanted - found


def _untagged_gitgraph(document: Any) -> set[str]:
    """As `_untagged`, for a git graph: a commit is keyed by its id, else its pointer.

    Each line between two commits is an edge, numbered in commit order: a
    commit's line from its first parent, then a merge's line.
    """
    found = {
        (key, source, target) for key, source, target in TAG.findall(render(document, items=True))
    }
    keys = [step.get("id") or f"/steps/{index}" for index, step in enumerate(document["steps"])]
    wanted = {(f"node:{key}", "", "") for key in keys}
    sources = {branch["name"]: branch.get("from") for branch in document["branches"][1:]}
    trunk = document["branches"][0]["name"]
    handles = {step["id"]: index for index, step in enumerate(document["steps"]) if "id" in step}
    tips: dict[str, int] = {}
    lines: list[tuple[int, int]] = []
    for index, step in enumerate(document["steps"]):
        on = step["on"]
        if on in tips:
            lines.append((tips[on], index))
        elif on in sources:
            source = sources[on] or trunk
            lines.append((tips[source] if source in tips else handles[source], index))
        if "merge" in step:
            lines.append((tips[step["merge"]], index))
        tips[on] = index
    wanted |= {(f"edge:{n}", keys[a], keys[b]) for n, (a, b) in enumerate(lines)}
    return {key for key, _, _ in wanted - found}


@pytest.mark.parametrize("path", _references("flow", "states", "lanes"), ids=lambda path: path.stem)
def test_graph_references_tag_every_node_and_edge(path: pathlib.Path) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    assert _untagged(document) == set()


def _untagged_graph(document: Any) -> set[str]:
    """As `_untagged`, for cycle, automaton and sankey.

    An automaton's arc carries every move between its two states and is keyed by
    the first; a cycle's hub is a node too.
    """
    found = {
        (key, source, target) for key, source, target in TAG.findall(render(document, items=True))
    }
    nodes = [*(document.get("nodes") or document.get("states") or ())]
    if "hub" in document:
        nodes.append(document["hub"])
    edges = document.get("edges") or document.get("transitions") or document.get("flows") or ()
    first: dict[tuple[str, str], int] = {}
    for index, edge in enumerate(edges):
        first.setdefault((edge["from"], edge["to"]), index)
    wanted = {(f"node:{node['id']}", "", "") for node in nodes}
    wanted |= {(f"edge:{i}", *ends) for ends, i in first.items()}
    return {key for key, _, _ in wanted - found}


def _untagged_argument(document: Any) -> set[str]:
    """As `_untagged`, for an argument: a connector is its point's `on`, by index.

    A bracketed group shares one connector, keyed by its first member, so only
    every point and the claim are required, and every edge found must be right.
    """
    tags = TAG.findall(render(document, items=True))
    points = document["points"]
    wanted = {f"node:{point['id']}" for point in points} | {"node:claim"}
    missing = wanted - {key for key, _, _ in tags}
    wrong = {
        key
        for key, source, target in tags
        if key.startswith("edge:")
        and (points[int(key[5:])]["id"], points[int(key[5:])]["on"]) != (source, target)
    }
    connected = {points[int(key[5:])]["on"] for key, _, _ in tags if key.startswith("edge:")}
    lonely = {f"node:{p['on']}" for p in points} - {f"node:{on}" for on in connected}
    return missing | wrong | lonely


def _edges_of(document: Any) -> tuple[list[str], list[tuple[str, str]]]:
    """The node ids and the numbered edges' ends of a usecase, wardley, pert or network."""
    kind = document["kind"]
    if kind == "usecase":
        nodes = [x["id"] for x in [*document["actors"], *document["usecases"]]]
        return nodes, [(e["from"], e["to"]) for e in document.get("edges", [])]
    if kind == "wardley":
        owners = [*document.get("anchors", []), *document["components"]]
        return [x["id"] for x in owners], [(x["id"], n) for x in owners for n in x.get("needs", [])]
    if kind == "pert":
        activities = document["activities"]
        ends = [(b, x["id"]) for x in activities for b in x.get("after", [])]
        return [x["id"] for x in activities], ends
    order = [network["id"] for network in document["networks"]]
    ends = [
        (host["id"], network)
        for host in document["hosts"]
        for network in sorted((n["network"] for n in host["networks"]), key=order.index)
    ]
    return [*order, *(host["id"] for host in document["hosts"])], ends


def _untagged_numbered(document: Any) -> set[str]:
    """As `_untagged`, for kinds whose edges are numbered in the order written.

    A network host's line is one stroke past every bus it joins, so only the
    attachments it draws apart are required there; every tag found must be right.
    """
    tags = TAG.findall(render(document, items=True))
    nodes, ends = _edges_of(document)
    wanted = {f"node:{node}" for node in nodes}
    if document["kind"] != "network":
        wanted |= {f"edge:{number}" for number in range(len(ends))}
    wrong = {
        key
        for key, source, target in tags
        if key.startswith("edge:") and ends[int(key[5:])] != (source, target)
    }
    return (wanted - {key for key, _, _ in tags}) | wrong


def _untagged_familytree(document: Any) -> set[str]:
    """As `_untagged`, for a family tree: a couple's lines join both partners and
    every child (`data-ds-also`), a child's drop the partners and that child."""
    svg = render(document, items=True)
    found = {key for key, _, _ in TAG.findall(svg)}
    wanted = {f"node:{person['id']}" for person in document["people"]}
    for number, couple in enumerate(document.get("couples", [])):
        wanted.add(f"edge:{number}")
        if couple.get("children"):
            also = re.search(rf'data-ds-item="edge:{number}"[^>]*data-ds-also="([^"]*)"', svg)
            if also is None or json.loads(html.unescape(also[1])) != couple["children"]:
                wanted.add(f"edge:{number} (children)")
    return wanted - found


@pytest.mark.parametrize(
    "kind",
    [
        "familytree",
        "usecase",
        "wardley",
        "pert",
        "network",
        "sequence",
        "tree",
        "mindmap",
        "entities",
        "gitgraph",
        "cycle",
        "automaton",
        "sankey",
        "argument",
    ],
)
def test_kind_references_tag_every_item(kind: str) -> None:
    paths = _references(kind)
    assert paths
    untagged = {
        "mindmap": _untagged_mindmap,
        "gitgraph": _untagged_gitgraph,
        "cycle": _untagged_graph,
        "automaton": _untagged_graph,
        "sankey": _untagged_graph,
        "argument": _untagged_argument,
        "familytree": _untagged_familytree,
        "usecase": _untagged_numbered,
        "wardley": _untagged_numbered,
        "pert": _untagged_numbered,
        "network": _untagged_numbered,
    }.get(kind, _untagged)
    for path in paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        assert untagged(document) == set(), path.stem


@pytest.mark.parametrize("node_id", ["report.ttf", "url(#external)", "currentColor"])
def test_item_ids_are_not_markup_to_the_safety_check(node_id: str) -> None:
    # An id is the author's data: one that looks like a font, a reference or a
    # colour must not fail the embedding-safety check, in either profile.
    rect = Rect("step", x=0.0, y=0.0, width=40.0, height=20.0, item=Item.node(node_id))
    scene = Scene(width=40.0, height=20.0, primitives=(rect,))
    for profile in ("inline", "standalone"):
        assert "data-ds-item=" in emit(scene, profile=profile, items=True)


def test_graph_tags_every_box_word_and_label() -> None:
    # Each tagging path on its own: a node's words, an edge's label and a
    # self-loop's label. A plain flow has no title or legend, so every <text>
    # and every box is some item's.
    doc = {
        "version": 1,
        "kind": "flow",
        "nodes": [{"id": "a", "text": "Start"}, {"id": "b", "text": "Retry"}],
        "edges": [
            {"from": "a", "to": "b", "label": "go"},
            {"from": "b", "to": "b", "label": "again"},
        ],
    }
    svg = render(doc, items=True)
    texts = re.findall(r"<text([^>]*)>(.*?)</text>", svg)
    owner = {re.sub("<[^>]+>", "", words): attrs for attrs, words in texts}
    assert 'data-ds-item="node:a"' in owner["Start"]
    assert 'data-ds-item="node:b"' in owner["Retry"]
    assert 'data-ds-item="edge:0"' in owner["go"]
    assert 'data-ds-item="edge:1" data-ds-from="b" data-ds-to="b"' in owner["again"]
    assert all("data-ds-item=" in rect for rect in re.findall(r"<rect[^>]*>", svg))


#: The list kinds (arsenal/project/ITEMS/spec.md § 3): each entry of the array is
#: an item, `<what>:<id>` when it has an id and `<what>:<index>` when it has none.
ENTRY_ITEMS: dict[str, tuple[tuple[str, str], ...]] = {
    "stack": (("items", "item"),),
    "columns": (("items", "item"),),
    "timeline": (("items", "item"), ("spans", "span")),
    "pyramid": (("levels", "level"),),
    "rings": (("rings", "ring"),),
    "funnel": (("stages", "stage"),),
    "pie": (("parts", "part"),),
    "waterfall": (("bars", "bar"),),
    "meter": (("meters", "meter"),),
    "rag": (("rows", "row"),),
    "clock": (("clocks", "clock"),),
    "packet": (("fields", "field"),),
    "coverage": (("cells", "cell"),),
    "journey": (("stages", "stage"),),
    "numberline": (("points", "point"), ("ranges", "range")),
}


@pytest.mark.parametrize("kind", sorted(ENTRY_ITEMS))
def test_list_kinds_tag_every_entry(kind: str) -> None:
    paths = _references(kind)
    assert paths
    for path in paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        found = set(re.findall(r'data-ds-item="([^"]*)"', render(document, items=True)))
        wanted = {
            f"{what}:{entry.get('id') or index}"
            for field, what in ENTRY_ITEMS[kind]
            for index, entry in enumerate(document.get(field, ()))
        }
        assert wanted == found, path.stem


def test_timeline_span_lights_the_entries_it_covers() -> None:
    document = {
        "version": 1,
        "kind": "timeline",
        "items": [{"id": "a", "text": "A"}, {"text": "B"}, {"id": "c", "text": "C"}, {"text": "D"}],
        "spans": [{"text": "gap", "from": "a", "to": "c"}],
    }
    svg = render(document, items=True)
    named = "[&quot;item:a&quot;, &quot;item:1&quot;, &quot;item:c&quot;]"
    assert f'data-ds-item="span:0" data-ds-with="{named}"' in svg
    assert "data-ds-with" not in render(document)


def _sunburst_paths(nodes: list[Any], prefix: str = "") -> list[str]:
    found: list[str] = []
    for index, node in enumerate(nodes):
        found.append(f"node:{prefix}{index}")
        found += _sunburst_paths(node.get("children", []), f"{prefix}{index}.")
    return found


def _structured(document: Any) -> set[str]:
    """Every item key the spec's § 3 table asks a structured kind to tag."""
    kind = document["kind"]
    get = document.get
    keys: list[str]
    if kind == "board":
        keys = [f"card:{i}" for i, _ in enumerate(get("cards", []))]
        keys += [f"column:{c['id']}" for c in get("columns", [])]
    elif kind == "venn":
        keys = [f"set:{s['id']}" for s in get("sets", [])]
        keys += [f"region:{i}" for i, _ in enumerate(get("regions", []))]
    elif kind == "treemap":
        keys = [f"part:{i}" for i, _ in enumerate(get("parts", []))]
        keys += [f"group:{g['id']}" for g in get("groups", [])]
    elif kind == "fishbone":
        keys = []
        for i, category in enumerate(get("categories", [])):
            keys.append(f"category:{i}")
            keys += [f"cause:{i}.{j}" for j, _ in enumerate(category.get("causes", []))]
    elif kind == "sunburst":
        keys = _sunburst_paths(get("nodes", []))
    elif kind == "barmodel":
        keys = [f"brace:{i}" for i, _ in enumerate(get("braces", []))]
        for r, bar in enumerate(get("bars", [])):
            if bar.get("text"):
                keys.append(f"bar:{bar.get('id') or r}")
            keys += [f"part:{part.get('id') or f'{r}.{c}'}" for c, part in enumerate(bar["parts"])]
    elif kind == "matrix":
        keys = [f"cell:{c.get('id') or i}" for i, c in enumerate(get("cells", []))]
        keys += [f"edge:{i}" for i, _ in enumerate(get("edges", []))]
    elif kind == "gantt":
        keys = [f"task:{t['id']}" for t in get("tasks", [])]
        keys += [f"group:{g['id']}" for g in get("groups", [])]
        keys += [f"edge:{i}" for i, _ in enumerate(get("edges", []))]
        keys += [f"mark:{i}" for i, _ in enumerate(get("marks", []))]
    elif kind == "timing":
        keys = [f"signal:{i}" for i, _ in enumerate(get("signals", []))]
        keys += [f"interval:{i}" for i, _ in enumerate(get("intervals", []))]
        keys += [f"marker:{i}" for i, _ in enumerate(get("markers", []))]
    elif kind == "railroad":
        keys = [f"rule:{rule['name']}" for rule in get("rules", [])]
    elif kind == "files":
        keys = [f"entry:{entry['path'].rstrip('/')}" for entry in get("entries", [])]
    elif kind == "chart":
        keys = []
        for i, series in enumerate(get("series", [])):
            if series.get("mark", "line") in ("line", "area"):
                keys.append(f"series:{i}")
            if series.get("mark", "line") != "area":
                keys += [f"point:{i}.{j}" for j, _ in enumerate(series["data"])]
    elif kind in ("quadrant", "scatter"):
        keys = [f"position:{i}" for i, _ in enumerate(get("positions", []))]
    else:
        assert kind == "curve"
        keys = [f"curve:{i}" for i, _ in enumerate(get("curves", []))]
        keys += [f"span:{i}" for i, _ in enumerate(get("spans", []))]
    return set(keys)


STRUCTURED = [
    "board",
    "venn",
    "treemap",
    "fishbone",
    "sunburst",
    "barmodel",
    "matrix",
    "gantt",
    "timing",
    "railroad",
    "files",
    "chart",
    "quadrant",
    "scatter",
    "curve",
]


@pytest.mark.parametrize("kind", STRUCTURED)
def test_structured_kinds_tag_every_item(kind: str) -> None:
    paths = _references(kind)
    assert paths
    for path in paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        found = set(re.findall(r'data-ds-item="([^"]*)"', render(document, items=True)))
        wanted = _structured(document)
        assert wanted - found == set(), path.stem
        # Files also tags the folders a path passes through without naming them.
        extra = {key for key in found - wanted if not key.startswith("entry:")}
        assert extra == set(), path.stem


def _with(svg: str, key: str) -> set[str]:
    """What the elements tagged `key` name in data-ds-with."""
    named: set[str] = set()
    for found in re.findall(rf'data-ds-item="{re.escape(key)}" data-ds-with="([^"]*)"', svg):
        named |= set(json.loads(found.replace("&quot;", '"')))
    return named


def test_neighbours_follow_what_the_document_says() -> None:
    board = {
        "version": 1,
        "kind": "board",
        "columns": [{"id": "todo", "text": "To do"}, {"id": "done", "text": "Done"}],
        "cards": [
            {"text": "A", "column": "todo"},
            {"text": "B", "column": "done"},
            {"text": "C", "column": "todo"},
        ],
    }
    assert _with(render(board, items=True), "column:todo") == {"card:0", "card:2"}
    gantt = json.loads((REFERENCE / "gantt-migration.json").read_text(encoding="utf-8"))
    svg = render(gantt, items=True)
    edge = gantt["edges"][0]
    assert _with(svg, "edge:0") == {f"task:{edge['from']}", f"task:{edge['to']}"}
    group = gantt["groups"][0]
    assert _with(svg, f"group:{group['id']}") == {f"task:{m}" for m in group["members"]}
