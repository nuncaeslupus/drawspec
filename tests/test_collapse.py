"""`drawspec.collapse`: folding a decision's branches (ITEMS spec § 4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from drawspec.collapse import COLLAPSE_KINDS, CollapseError, branches, collapse
from drawspec.schema._validate import validate_document

REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "reference"

FLOW: dict[str, Any] = {
    "version": 1,
    "kind": "flow",
    "nodes": [
        {"id": "ask", "text": "OK?", "role": "decision"},
        {"id": "yes", "text": "Ship"},
        {"id": "fix", "text": "Fix"},
        {"id": "retest", "text": "Retest"},
        {"id": "done", "text": "Done"},
    ],
    "edges": [
        {"from": "ask", "to": "yes", "label": "yes"},
        {"from": "ask", "to": "fix", "label": "no"},
        {"from": "fix", "to": "retest"},
        {"from": "yes", "to": "done"},
        {"from": "retest", "to": "done"},
    ],
}


def _references() -> list[Path]:
    return [
        path
        for path in sorted(REFERENCE.glob("*.json"))
        if json.loads(path.read_text()).get("kind") in COLLAPSE_KINDS
    ]


def test_branches_are_the_edges_out_of_decisions() -> None:
    assert branches(FLOW) == [0, 1]
    assert branches({**FLOW, "kind": "tree"}) == []


def test_collapse_folds_what_only_the_branch_reaches() -> None:
    result = collapse(FLOW, [1])
    ids = [node["id"] for node in result["nodes"]]
    assert "fix" not in ids and "retest" not in ids
    assert "done" in ids  # also reached through "yes"
    stub = result["nodes"][-1]
    assert stub == {"id": "collapsed-1", "text": "… no", "role": "note"}
    assert result["edges"][1] == {"from": "ask", "to": "collapsed-1", "label": "no"}
    assert FLOW["nodes"][2]["id"] == "fix"  # the input is untouched
    assert collapse(FLOW, []) == FLOW


def test_collapse_refuses_an_edge_not_out_of_a_decision() -> None:
    with pytest.raises(CollapseError, match="/edges/2"):
        collapse(FLOW, [2])


@pytest.mark.parametrize("path", _references(), ids=lambda path: path.stem)
def test_every_reference_result_validates(path: Path) -> None:
    document = json.loads(path.read_text())
    every = branches(document)
    for chosen in [[index] for index in every] + [every]:
        assert validate_document(collapse(document, chosen)) == (), (path.name, chosen)
