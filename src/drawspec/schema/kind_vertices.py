"""The `vertices` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import (
    _did_you_mean,
    _is_number,
    _listed,
    _optional_number,
    _pointer,
)
from drawspec.schema._common_kind import common_fields, named, refused, repeated_ids
from drawspec.schema._constants import VERTICES_GROUP_MAX
from drawspec.schema._maths import Vertex, VertexEdge, Vertices
from drawspec.schema._model import Document, Violation

VERTICES_REFUSED: Final = {
    "label": "an edge carries a `weight`, a number; words on arrows are a `flow` or an `automaton`",
    "nodes": "a graph's circles are its `vertices`; boxes with words in them are a `flow`",
    "start": "a machine with a start state is an `automaton`; a route is `shortest`",
    "transitions": "a Markov chain's moves are `edges` with a `weight`, and `chain` checks them",
}

_vertices_refusal = refused(VERTICES_REFUSED)

#: How far a state's outgoing probabilities may be from 1: thirds written to 2 places.
CHAIN_SLACK: Final = 0.011


def _vertices_violations(document: Mapping[str, Any]) -> list[Violation]:
    vertices, edges = _listed(document, "vertices"), _listed(document, "edges")
    found = repeated_ids(vertices, "vertices")
    names = named(vertices)
    chain = document.get("chain") is True
    directed = chain or document.get("directed") is True
    if chain and document.get("directed") is False:
        found.append(Violation("/directed", "a Markov chain's moves have a direction."))
    groups = {v["group"] for v in vertices if isinstance(v, dict) and "group" in v}
    if len(groups) > VERTICES_GROUP_MAX:
        found.append(
            Violation("/vertices", f"{len(groups)} groups; past {VERTICES_GROUP_MAX} fills blur.")
        )
    joined: set[tuple[str, str]] = set()
    leaving: dict[str, float] = defaultdict(float)
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            continue
        ends = (edge.get("from"), edge.get("to"))
        for field, end in zip(("from", "to"), ends, strict=True):
            if isinstance(end, str) and end not in names:
                found.append(
                    Violation(
                        _pointer("edges", index, field),
                        f"no vertex has the id {end!r}.{_did_you_mean(end, names)}",
                    )
                )
        if not (isinstance(ends[0], str) and isinstance(ends[1], str)):
            continue
        pair = (ends[0], ends[1])
        if pair in joined or (not directed and pair[::-1] in joined):
            found.append(Violation(_pointer("edges", index), f"{pair[0]!r} and {pair[1]!r} twice."))
        joined.add(pair)
        weight: Any = edge.get("weight")
        if chain and not (_is_number(weight) and 0 < weight <= 1):
            found.append(
                Violation(
                    _pointer("edges", index, "weight"),
                    "a Markov chain's move carries its probability, above 0 and at most 1.",
                )
            )
        elif _is_number(weight):
            leaving[pair[0]] += weight
    if chain and not found:
        for name, index in names.items():
            if abs(leaving[name] - 1) > CHAIN_SLACK:
                found.append(
                    Violation(
                        _pointer("vertices", index),
                        f"the moves out of {name!r} add up to {leaving[name]:g}, not 1. "
                        f"Staying put is a move too: an edge from {name!r} to itself.",
                    )
                )
    return found + _shortest_violations(document, names, edges, directed)


def _shortest_violations(
    document: Mapping[str, Any], names: Mapping[str, int], edges: list[Any], directed: bool
) -> list[Violation]:
    route = document.get("shortest")
    if not isinstance(route, dict):
        return []
    found = [
        Violation(
            _pointer("shortest", field),
            f"no vertex has the id {route[field]!r}.{_did_you_mean(route[field], names)}",
        )
        for field in ("from", "to")
        if isinstance(route.get(field), str) and route[field] not in names
    ]
    for index, edge in enumerate(edges):
        if isinstance(edge, dict) and _is_number(edge.get("weight")) and edge["weight"] < 0:
            found.append(
                Violation(_pointer("edges", index, "weight"), "a distance cannot be negative.")
            )
    if found or not (isinstance(route.get("from"), str) and isinstance(route.get("to"), str)):
        return found
    links = [
        VertexEdge(e["from"], e["to"], _optional_number(e.get("weight")))
        for e in edges
        if isinstance(e, dict) and isinstance(e.get("from"), str) and isinstance(e.get("to"), str)
    ]
    if route["from"] == route["to"] or not shortest_route(
        links, directed, route["from"], route["to"]
    ):
        found.append(
            Violation("/shortest", f"no route runs from {route['from']!r} to {route['to']!r}.")
        )
    return found


def shortest_route(
    edges: list[VertexEdge], directed: bool, start: str, goal: str
) -> tuple[int, ...]:
    """The edges of the lightest route, by index (Dijkstra); empty when there is none.

    An edge with no weight counts 1, so an unweighted graph's route is the fewest edges.
    Two routes that weigh the same are settled by the order the edges are written in.
    """
    around: dict[str, list[tuple[str, float, int]]] = defaultdict(list)
    for index, edge in enumerate(edges):
        cost = 1.0 if edge.weight is None else edge.weight
        around[edge.source].append((edge.target, cost, index))
        if not directed:
            around[edge.target].append((edge.source, cost, index))
    best: dict[str, tuple[float, tuple[int, ...]]] = {start: (0.0, ())}
    waiting = {start}
    while waiting:
        here = min(waiting, key=lambda name: best[name])
        waiting.discard(here)
        spent, way = best[here]
        for there, cost, index in around[here]:
            found = (spent + cost, (*way, index))
            if there not in best or _lighter(found, best[there]):
                best[there] = found
                waiting.add(there)
    return best[goal][1] if goal in best else ()


def _lighter(one: tuple[float, tuple[int, ...]], other: tuple[float, tuple[int, ...]]) -> bool:
    """Whether route `one` beats `other`: by weight, then by the edges written first."""
    if math.isclose(one[0], other[0], rel_tol=1e-9):  # 0.1 + 0.2 weighs the same as 0.3
        return one[1] < other[1]
    return one[0] < other[0]


def _vertices_document(document: Mapping[str, Any]) -> Document:
    route = document.get("shortest")
    return Document(
        **common_fields(document),
        vertices=Vertices(
            directed=bool(document.get("directed", False) or document.get("chain", False)),
            layout=str(document.get("layout", "auto")),
            shortest=(route["from"], route["to"]) if route else None,
            vertices=tuple(
                Vertex(
                    id=entry["id"],
                    text=entry.get("text", entry["id"]),
                    group=entry.get("group", ""),
                )
                for entry in document["vertices"]
            ),
            edges=tuple(
                VertexEdge(
                    source=entry["from"],
                    target=entry["to"],
                    weight=_optional_number(entry.get("weight")),
                    strong=entry.get("role") == "strong",
                    id=entry.get("id", ""),
                )
                for entry in document.get("edges", ())
            ),
        ),
    )
