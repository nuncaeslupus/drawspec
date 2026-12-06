"""Collapse a decision's branches: the document without what only they lead to.

    collapse(document, [3])  # edge 3 leaves a `decision` node

A branch is an edge, by its index in `edges`, that leaves a node with role
`decision` in a `flow` or `lanes` document. Collapsing it removes every node
reachable only through it, and every edge touching those nodes, and draws one
stub in their place: a `note` node, `… <the branch's label>`, that the branch
now points to. A node also reachable another way stays. Groups lose the removed
members, and a group left empty goes.

The result is a new document, laid out again when drawn: hiding a branch in
place would leave a hole. Used by the playground (ITEMS spec § 4); a static SVG
is always the whole drawing.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from typing import Any

from drawspec.errors import DrawspecError

__all__ = ["COLLAPSE_KINDS", "CollapseError", "branches", "collapse"]

#: The kinds whose `decision` nodes can have their branches collapsed.
COLLAPSE_KINDS = ("flow", "lanes")


class CollapseError(DrawspecError):
    """A branch that cannot be collapsed: not an edge, or not out of a decision."""


def branches(document: Mapping[str, Any]) -> list[int]:
    """The indexes of every edge that leaves a `decision` node, in edge order."""
    if document.get("kind") not in COLLAPSE_KINDS:
        return []
    decisions = {
        node.get("id") for node in document.get("nodes", ()) if node.get("role") == "decision"
    }
    return [
        index
        for index, edge in enumerate(document.get("edges", ()))
        if edge.get("from") in decisions
    ]


def _reachable(starts: Iterable[str], edges: list[tuple[str, str]]) -> set[str]:
    seen: set[str] = set()
    stack = list(starts)
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        stack.extend(target for source, target in edges if source == node)
    return seen


def collapse(document: Mapping[str, Any], collapsed: Iterable[int]) -> dict[str, Any]:
    """`document` with each branch in `collapsed` folded into a stub.

    Raises:
        CollapseError: a branch that is not an edge out of a `decision` node.
    """
    chosen = sorted(set(collapsed))
    result = copy.deepcopy(dict(document))
    if not chosen:
        return result
    allowed = set(branches(document))
    for index in chosen:
        if index not in allowed:
            raise CollapseError(
                f"/edges/{index}: only an edge out of a `decision` node in a "
                f"{' or '.join(COLLAPSE_KINDS)} can be collapsed"
            )
    nodes = result.get("nodes", [])
    edges = result.get("edges", [])
    pairs = [(edge["from"], edge["to"]) for edge in edges]
    targets = {target for _, target in pairs}
    # Where reading starts: nodes nothing points to (the first node, if every one is).
    roots = [node["id"] for node in nodes if node["id"] not in targets] or [nodes[0]["id"]]
    open_pairs = [pair for index, pair in enumerate(pairs) if index not in chosen]
    kept = _reachable(roots, open_pairs)
    # A collapsed branch's decision must itself be kept for its stub to hang off.
    gone = {node["id"] for node in nodes} - kept
    stubs: list[dict[str, Any]] = []
    by_id = {node["id"]: node for node in nodes}
    for index in chosen:
        edge = edges[index]
        if edge["from"] in gone:
            continue
        stub_id = f"collapsed-{index}"
        stub: dict[str, Any] = {
            "id": stub_id,
            "text": f"… {edge['label']}" if edge.get("label") else "…",
            "role": "note",
        }
        # In `lanes` the stub sits in the lane the branch went to.
        target = by_id.get(edge["to"])
        if target is not None and "actor" in target:
            stub["actor"] = target["actor"]
        stubs.append(stub)
        edge["to"] = stub_id
    result["nodes"] = [node for node in nodes if node["id"] not in gone] + stubs
    result["edges"] = [
        edge for edge in edges if edge["from"] not in gone and edge["to"] not in gone
    ]
    # A stub joins the phase its branch went into, which keeps that phase alive
    # (a loop back stays beside its decision):
    # with phases, every step is in exactly one and arrows never run backwards.
    phase_of = {m: i for i, phase in enumerate(result.get("phases", ())) for m in phase["members"]}
    for stub, index in zip(
        stubs, [i for i in chosen if edges[i]["to"].startswith("collapsed-")], strict=True
    ):
        if "phases" in result:
            # A branch looping back to an earlier phase keeps its stub beside the decision.
            here = phase_of.get(edges[index]["from"])
            phase = phase_of.get(document["edges"][index]["to"], here)
            if here is not None and phase is not None and phase < here:
                phase = here
            if phase is not None:
                result["phases"][phase]["members"].append(stub["id"])
    for name in ("groups", "phases"):
        if name in result:
            kept_sets = []
            for group in result[name]:
                members = [member for member in group.get("members", ()) if member not in gone]
                if members:
                    kept_sets.append({**group, "members": members})
            result[name] = kept_sets
    if len(result.get("phases", ())) < 2:
        # One phase left is no division at all.
        result.pop("phases", None)
    if "lanes" in result:
        # A lane nobody is left in would be an empty strip.
        actors = {node.get("actor") for node in result["nodes"]}
        result["lanes"] = [lane for lane in result["lanes"] if lane in actors]
    return result
