"""The `coverage` kind: its checks, refusals, the lattice and the parse into a `Document`."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import _is_number, _listed, _optional_number, _pointer
from drawspec.schema._constants import COVERAGE_CELL_MAX
from drawspec.schema._model import CoverageCell, Document, Violation

#: Why a coverage has no place for a field an author may reach for.
COVERAGE_REFUSED: Final = {
    "edges": "cells overlap by where they sit on the lattice; nothing is joined by a line",
    "overlap_of": (
        "the overlap is a fraction of the diameter (`overlap`): a share of the area is not "
        "supported yet"
    ),
    "radius": (
        "the cells are equal and the size is derived from the canvas; what the drawing "
        "states is the `overlap`"
    ),
    "sets": "a coverage has `cells`; a Venn diagram says what overlaps, not how much",
}

#: Rows of `(first column, cells)` per count, in units of the centre distance, so
#: every cell of the lattice sits a whole step from its neighbours (a hex row below
#: starts half a step across). Rows are filled from the top, in the order written.
_HEX_ROWS: Final = {
    2: ((0.0, 2),),
    3: ((0.0, 2), (0.5, 1)),
    4: ((0.0, 2), (0.5, 2)),
    5: ((0.0, 3), (0.5, 2)),
    6: ((0.0, 3), (0.5, 3)),
    7: ((0.5, 2), (0.0, 3), (0.5, 2)),
    8: ((0.0, 3), (0.5, 3), (0.0, 2)),
}
_SQUARE_ROWS: Final = {
    2: ((0.0, 2),),
    3: ((0.0, 2), (0.0, 1)),
    4: ((0.0, 2), (0.0, 2)),
    5: ((0.0, 3), (0.0, 2)),
    6: ((0.0, 3), (0.0, 3)),
    7: ((0.0, 4), (0.0, 3)),
    8: ((0.0, 4), (0.0, 4)),
}
_EPSILON: Final = 1e-9


def coverage_lattice(layout: str, count: int) -> tuple[tuple[float, float], ...]:
    """The centres of `count` cells, in units of the distance between neighbours."""
    if layout == "row":
        return tuple((float(i), 0.0) for i in range(count))
    rows = (_HEX_ROWS if layout == "hex" else _SQUARE_ROWS)[count]
    height = math.sqrt(3) / 2 if layout == "hex" else 1.0
    return tuple(
        (start + column, row * height)
        for row, (start, width) in enumerate(rows)
        for column in range(width)
    )


def coverage_limit(layout: str, count: int) -> float:
    """The overlap at which two cells that are not neighbours would first touch.

    Neighbours are the pairs one step apart. The nearest pair that is not is
    `m` steps apart, and touches when `m * 2r(1 - overlap) = 2r`, that is at
    `overlap = 1 - 1/m`: sqrt(3) on a hex lattice (0.4226), sqrt(2) on a square
    one (0.2929), 2 in a row (0.5). A cluster with no such pair has no limit
    short of 1, where the neighbours coincide.
    """
    centres = coverage_lattice(layout, count)
    apart = [
        math.dist(a, b)
        for index, a in enumerate(centres)
        for b in centres[index + 1 :]
        if math.dist(a, b) > 1 + _EPSILON
    ]
    return 1 - 1 / min(apart) if apart else 1.0


def _coverage_refusal(violation: Violation) -> Violation:
    """A structural refusal in a coverage, told what this kind means by it."""
    name = violation.pointer.split("/")[-1]
    if name in COVERAGE_REFUSED and "is not a known field" in violation.message:
        return Violation(violation.pointer, f"{name!r}: {COVERAGE_REFUSED[name]}.")
    if violation.pointer == "/cells" and "needs at least" in violation.message:
        return Violation(
            violation.pointer,
            f"a coverage needs 2 to {COVERAGE_CELL_MAX} cells: one circle overlaps nothing.",
        )
    return violation


def _coverage_violations(document: Mapping[str, Any]) -> list[Violation]:
    """Unique cell ids, and an overlap strictly between 0 and the lattice's limit."""
    found: list[Violation] = []
    cells = _listed(document, "cells")
    seen: dict[str, int] = {}
    for index, entry in enumerate(cells):
        identifier = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(identifier, str):
            continue
        if identifier in seen:
            found.append(
                Violation(_pointer("cells", index, "id"), f"duplicate cell id {identifier!r}")
            )
        else:
            seen[identifier] = index
    overlap: Any = document.get("overlap")
    if not _is_number(overlap):
        return found
    if overlap <= 0 or overlap >= 1:
        found.append(
            Violation(
                "/overlap",
                f"an overlap of {overlap} is outside 0 to 1 (exclusive): it is the share of "
                f"the diameter two neighbours share, so 0.18 is 18 %.",
            )
        )
        return found
    layout = document.get("layout", "hex")
    if layout in ("hex", "row", "square") and 2 <= len(cells) <= COVERAGE_CELL_MAX:
        limit = coverage_limit(str(layout), len(cells))
        if overlap >= limit:
            found.append(
                Violation(
                    "/overlap",
                    f"an overlap of {overlap:g} makes cells that are not neighbours touch on a "
                    f"{layout} lattice of {len(cells)} cells, which happens from {limit:.4f} "
                    f"({limit * 100:.1f} % of the diameter). Use less overlap, or a different "
                    f"`layout`.",
                )
            )
    return found


def _coverage_document(document: Mapping[str, Any]) -> Document:
    """A coverage: its cells in the order written, the lattice and the overlap."""
    return Document(
        kind=str(document["kind"]),
        title=str(document.get("title", "")),
        description=str(document.get("description", "")),
        caption=str(document.get("caption", "")),
        width=_optional_number(document.get("width")),
        height=_optional_number(document.get("height")),
        height_binding=bool(document.get("height_binding", False)),
        theme=str(document.get("theme", "")),
        coverage_layout=str(document.get("layout", "hex")),
        coverage_overlap=float(document["overlap"]),
        coverage_centre_marks=bool(document.get("centre_marks", True)),
        coverage_note=str(document.get("note", "")),
        coverage_cells=tuple(
            CoverageCell(id=entry["id"], text=entry.get("text", ""), role=entry.get("role", "step"))
            for entry in document["cells"]
        ),
    )
