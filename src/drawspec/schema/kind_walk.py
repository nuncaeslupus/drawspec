"""The `walk` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import _is_number, _listed
from drawspec.schema._common_kind import common_fields, not_for, outside, refused, repeated_ids
from drawspec.schema._constants import WALK_STEP_MAX
from drawspec.schema._maths import Walk, WalkPath
from drawspec.schema._model import Document, Violation

WALK_REFUSED: Final = {
    "axes": "the axes carry names and no numbers: `horizontal` and `vertical`",
    "data": "the paths are drawn by chance from the model; numbers you know are a `chart` line",
    "sigma": "say `volatility`",
    "ticks": "the paths are made up, so their axes carry no numbers to read off",
}

_walk_refusal = refused(WALK_REFUSED)


def _walk_violations(document: Mapping[str, Any]) -> list[Violation]:
    found = repeated_ids(_listed(document, "paths"), "paths")
    found += outside(document, (), "steps", 4, WALK_STEP_MAX, "finer than that is not seen")
    found += outside(document, (), "seed", 0, 2**31, "it only has to be a whole number")
    model = document.get("model", "brownian")
    if model == "coin":
        found += not_for(document, (), ("drift", "volatility"), "a coin's steps are one up or down")
    start: Any = document.get("start", 1)
    if model == "geometric":
        if _is_number(start) and start <= 0:
            found.append(Violation("/start", "a geometric walk multiplies: start above 0."))
        found += outside(document, (), "volatility", 0, 2, "it is a rate over the whole drawing")
        found += outside(document, (), "drift", -5, 5, "it is a rate over the whole drawing")
    volatility: Any = document.get("volatility", 1)
    if _is_number(volatility) and volatility < 0:
        found.append(Violation("/volatility", "must not be negative."))
    return found


def _walk_document(document: Mapping[str, Any]) -> Document:
    model = str(document.get("model", "brownian"))
    return Document(
        **common_fields(document),
        walk=Walk(
            model=model,
            start=float(document.get("start", 1 if model == "geometric" else 0)),
            drift=float(document.get("drift", 0)),
            volatility=float(document.get("volatility", 0.3 if model == "geometric" else 1)),
            steps=int(document.get("steps", 40 if model == "coin" else 120)),
            seed=int(document.get("seed", 1)),
            mean=document.get("mean"),
            spread=bool(document.get("spread", False)),
            across=str(document.get("horizontal", "")),
            up=str(document.get("vertical", "")),
            paths=tuple(
                WalkPath(id=entry.get("id", ""), text=entry.get("text", ""))
                for entry in document["paths"]
            ),
        ),
    )
