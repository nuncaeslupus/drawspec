"""The `mesh` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._common_kind import common_fields, not_for, outside, refused
from drawspec.schema._constants import MESH_COLUMN_MAX, MESH_ROW_MAX, MESH_VALUE_MAX
from drawspec.schema._maths import Mesh
from drawspec.schema._model import Document, Violation

MESH_REFUSED: Final = {
    "nodes": "the nodes are placed for you, `columns` by `rows` on the `outline`",
    "scale": "`low` and `high` name the ends of the key",
    "stress": "say how it changes `along` the part and `across` it",
    "values": "say how the amount changes `along` the part and `across` it: each a few numbers",
}

_mesh_refusal = refused(MESH_REFUSED)


def _mesh_violations(document: Mapping[str, Any]) -> list[Violation]:
    found = outside(document, (), "rows", 1, MESH_ROW_MAX, "finer than that is a grey patch")
    found += outside(document, (), "columns", 2, MESH_COLUMN_MAX, "finer than that is a grey patch")
    found += outside(document, (), "taper", 0.2, 1, "it is the free end's height over the other's")
    plate = document.get("outline", "beam") == "plate-hole"
    if plate:
        found += not_for(document, (), ("taper", "fixed"), "a plate is pulled, not held")
        columns: Any = document.get("columns", 16)
        if type(columns) is int and columns % 8:
            found.append(
                Violation(
                    "/columns",
                    f"{columns} columns round a hole miss the plate's corners: a multiple of 8.",
                )
            )
        if document.get("load", "pull") in ("tip", "top"):
            found.append(Violation("/load", "a plate with a hole takes `pull` or `none`."))
    for name in ("along", "across"):
        values = document.get(name)
        if isinstance(values, list) and len(values) > MESH_VALUE_MAX:
            found.append(
                Violation(f"/{name}", f"{len(values)} numbers; {MESH_VALUE_MAX} are enough.")
            )
    shaded = "along" in document or "across" in document
    if not shaded:
        found += not_for(document, (), ("low", "high"), "nothing is shaded without `along`")
    elif ("low" in document) != ("high" in document):
        found.append(Violation("/low", "a key names both its ends: `low` and `high`."))
    if document.get("load", "pull" if plate else "none") == "none":
        found += not_for(document, (), ("load_text",), "there is no `load` to name")
    if document.get("load") == "pull" and document.get("fixed") in ("right", "both"):
        found.append(Violation("/load", "a beam held at its right end is not pulled there."))
    if document.get("load") == "tip" and document.get("fixed") in ("right", "both"):
        found.append(Violation("/load", "a load at the tip needs the right end free."))
    return found


def _mesh_document(document: Mapping[str, Any]) -> Document:
    plate = document.get("outline") == "plate-hole"
    return Document(
        **common_fields(document),
        mesh=Mesh(
            outline=str(document.get("outline", "beam")),
            columns=int(document.get("columns", 16 if plate else 8)),
            rows=int(document.get("rows", 4)),
            elements=str(document.get("elements", "triangles")),
            taper=float(document.get("taper", 1)),
            along=tuple(float(value) for value in document.get("along", ())),
            across=tuple(float(value) for value in document.get("across", ())),
            fixed=str(document.get("fixed", "none")),
            load=str(document.get("load", "pull" if plate else "none")),
            load_text=str(document.get("load_text", "")),
            low=str(document.get("low", "")),
            high=str(document.get("high", "")),
        ),
    )
