"""The `transform` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from drawspec.linear import svd
from drawspec.schema._checks import _is_number, _listed
from drawspec.schema._common_kind import common_fields, refused
from drawspec.schema._maths import Transform
from drawspec.schema._model import Document, Violation

TRANSFORM_REFUSED: Final = {
    "angle": "write the turn as its `matrix`, [[cos, -sin], [sin, cos]]",
    "vectors": "the arrows are the shape's own: a circle's axes, a square's sides",
}

_transform_refusal = refused(TRANSFORM_REFUSED)

#: How much a matrix may stretch: past it the unit shape beside the result is a dot.
TRANSFORM_STRETCH_MAX: Final = 6.0
#: And the least the larger stretch may be, for the same reason the other way round.
TRANSFORM_STRETCH_MIN: Final = 0.25


def _transform_violations(document: Mapping[str, Any]) -> list[Violation]:
    found: list[Violation] = []
    matrix = _listed(document, "matrix")
    if len(matrix) > 2:
        found.append(
            Violation("/matrix/2", "two rows of two: only a map of the plane can be drawn flat.")
        )
    if document.get("style") == "svd" and document.get("shape", "circle") != "circle":
        found.append(
            Violation("/shape", "the decomposition is read off a circle: leave `shape` out.")
        )
    if document.get("style") == "svd" and "name" in document:
        found.append(Violation("/name", "the three steps are named for you."))
    rows = [r for r in matrix if isinstance(r, list) and len(r) == 2 and all(map(_is_number, r))]
    if found or len(matrix) != 2 or len(rows) != 2:
        return found
    largest = svd(((rows[0][0], rows[0][1]), (rows[1][0], rows[1][1]))).stretch[0]
    if not TRANSFORM_STRETCH_MIN <= largest <= TRANSFORM_STRETCH_MAX:
        found.append(
            Violation(
                "/matrix",
                f"it stretches by {largest:.3g} at most, and beside the unit shape that is "
                f"drawable from {TRANSFORM_STRETCH_MIN:g} to {TRANSFORM_STRETCH_MAX:g}. Multiply "
                f"the matrix by a number: the shape of the result is the same.",
            )
        )
    return found


def _transform_document(document: Mapping[str, Any]) -> Document:
    (a, b), (c, d) = document["matrix"]
    return Document(
        **common_fields(document),
        transform=Transform(
            matrix=((float(a), float(b)), (float(c), float(d))),
            shape=str(document.get("shape", "circle")),
            style=str(document.get("style", "map")),
            name=str(document.get("name", "A")),
            labels=bool(document.get("labels", True)),
        ),
    )
