"""The `contour` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import _listed
from drawspec.schema._common_kind import common_fields, not_for, outside, refused, repeated_ids
from drawspec.schema._constants import CONTOUR_LEVEL_MAX, CONTOUR_STEP_MAX
from drawspec.schema._maths import Contour, Descent
from drawspec.schema._model import Document, Violation

CONTOUR_REFUSED: Final = {
    "data": "the level curves are computed from a named `surface`; measured fields are not drawn",
    "formula": "name a `surface`: a bowl, two basins or a saddle",
    "function": "name a `surface`: a bowl, two basins or a saddle",
    "learning_rate": "say `rate`: 1 is where a bowl stops converging",
}

_contour_refusal = refused(CONTOUR_REFUSED)


def _contour_violations(document: Mapping[str, Any]) -> list[Violation]:
    paths = _listed(document, "paths")
    found = repeated_ids(paths, "paths")
    surface = document.get("surface", "bowl")
    if surface != "bowl":
        found += not_for(document, (), ("stretch", "tilt"), f"it shapes a bowl, not a {surface}")
    if surface == "saddle":
        found += not_for(document, (), ("minimum",), "a saddle has no lowest point")
    found += outside(document, (), "stretch", 1, 6, "1 is round, 6 a ravine")
    found += outside(document, (), "tilt", -90, 90, "it is an angle in degrees")
    found += outside(document, (), "levels", 3, CONTOUR_LEVEL_MAX, "more lines than that blur")
    for index, path in enumerate(paths):
        if isinstance(path, dict):
            at = ("paths", index)
            found += outside(path, at, "rate", 0.02, 0.98, "at 1 the steps no longer settle")
            found += outside(path, at, "momentum", 0, 0.9, "it is the share of a step kept")
            found += outside(
                path, at, "steps", 1, CONTOUR_STEP_MAX, "more dots than that are a line"
            )
    return found


def _contour_document(document: Mapping[str, Any]) -> Document:
    return Document(
        **common_fields(document),
        contour=Contour(
            surface=str(document.get("surface", "bowl")),
            stretch=float(document.get("stretch", 2)),
            tilt=float(document.get("tilt", 20)),
            levels=int(document.get("levels", 7)),
            minimum=str(document.get("minimum", "")),
            across=str(document.get("horizontal", "")),
            up=str(document.get("vertical", "")),
            paths=tuple(
                Descent(
                    start=entry["from"],
                    id=entry.get("id", ""),
                    text=entry.get("text", ""),
                    rate=float(entry.get("rate", 0.3)),
                    momentum=float(entry.get("momentum", 0)),
                    steps=int(entry.get("steps", 12)),
                )
                for entry in document.get("paths", ())
            ),
        ),
    )
