"""The `array` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import _listed, _pointer
from drawspec.schema._common_kind import common_fields, refused, repeated_ids
from drawspec.schema._constants import ARRAY_CELL_MAX, ARRAY_MARK_MAX
from drawspec.schema._maths import Array, ArrayMark, ArrayRow
from drawspec.schema._model import Document, Violation

ARRAY_REFUSED: Final = {
    "cells": "an array has `rows`, each with its `cells`; a table with headings is a `matrix`",
    "columns": "a table with headings is a `matrix`; an array's cells are numbered, not named",
    "edges": "the arrow from a row to the next is drawn already; `then` names it",
    "items": "an array's boxes are the `cells` of its `rows`",
}

_array_refusal = refused(ARRAY_REFUSED)


def _array_violations(document: Mapping[str, Any]) -> list[Violation]:
    rows = _listed(document, "rows")
    found = repeated_ids(rows, "rows")
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        cells = row.get("cells")
        count = len(cells) if isinstance(cells, list) else 0
        if count > ARRAY_CELL_MAX:
            found.append(
                Violation(
                    _pointer("rows", index, "cells"),
                    f"{count} cells; past {ARRAY_CELL_MAX} they are counted, not read. Show the "
                    f"part that matters, with `…` in a cell for the rest.",
                )
            )
        if "then" in row and (index == len(rows) - 1 or document.get("arrows") is False):
            found.append(
                Violation(
                    _pointer("rows", index, "then"),
                    "it names the arrow to the next row, and there is no such arrow.",
                )
            )
        marks = row.get("marks")
        marks = marks if isinstance(marks, list) else []
        if len(marks) > ARRAY_MARK_MAX:
            found.append(
                Violation(
                    _pointer("rows", index, "marks"),
                    f"{len(marks)} marks on one row; {ARRAY_MARK_MAX} are the most it can hold.",
                )
            )
        for place, mark in enumerate(marks):
            if not isinstance(mark, dict):
                continue
            at = _pointer("rows", index, "marks", place)
            first: Any = mark.get("at")
            last: Any = mark.get("to", first)
            for name, value in (("at", first), ("to", last)):
                if type(value) is int and not 0 <= value < count:
                    found.append(
                        Violation(
                            f"{at}/{name}",
                            f"there is no cell {value}: they are numbered from 0 to {count - 1}.",
                        )
                    )
            if type(first) is int and type(last) is int and last < first:
                found.append(Violation(f"{at}/to", f"must not come before `at`, {first}."))
            if mark.get("role", "point") == "point" and not mark.get("text"):
                found.append(
                    Violation(f"{at}/text", "a pointer needs its name; a `role` may go without.")
                )
    every = [m for r in rows if isinstance(r, dict) for m in _marks(r)]
    clash = {m["id"] for m in every if "id" in m} & {
        r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)
    }
    if clash or len({m["id"] for m in every if "id" in m}) < sum("id" in m for m in every):
        found.append(Violation("/rows", "two rows or marks share an id."))
    return found


def _marks(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    marks = row.get("marks")
    entries = marks if isinstance(marks, list) else []
    return [m for m in entries if isinstance(m, dict) and isinstance(m.get("id", ""), str)]


def _array_document(document: Mapping[str, Any]) -> Document:
    return Document(
        **common_fields(document),
        array=Array(
            direction=str(document.get("direction", "down")),
            indices=bool(document.get("indices", False)),
            arrows=bool(document.get("arrows", True)),
            rows=tuple(
                ArrayRow(
                    cells=tuple(entry["cells"]),
                    id=entry.get("id", ""),
                    text=entry.get("text", ""),
                    then=entry.get("then", ""),
                    marks=tuple(
                        ArrayMark(
                            at=mark["at"],
                            to=mark.get("to", mark["at"]),
                            text=mark.get("text", ""),
                            role=mark.get("role", "point"),
                            id=mark.get("id", ""),
                        )
                        for mark in entry.get("marks", ())
                    ),
                )
                for entry in document["rows"]
            ),
        ),
    )
