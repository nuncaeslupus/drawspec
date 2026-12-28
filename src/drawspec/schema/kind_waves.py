"""The `waves` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import _did_you_mean, _listed, _pointer
from drawspec.schema._common_kind import (
    common_fields,
    named,
    not_for,
    outside,
    refused,
    repeated_ids,
)
from drawspec.schema._maths import Wave, Waves
from drawspec.schema._model import Document, Violation

WAVES_REFUSED: Final = {
    "data": "say a wave by its `shape` and `cycles`; a measured signal is a `chart`",
    "frequency": "say `cycles`, how many fit across the drawing: the axis has no unit",
    "signals": "digital levels against a clock are a `timing` diagram; these are `waves`",
    "values": "digital levels against a clock are a `timing` diagram; a wave is a `shape`",
}

_waves_refusal = refused(WAVES_REFUSED)

#: The fields each shape has no use for.
_IDLE: Final = {
    "sum": ("cycles", "amplitude", "phase", "stretch", "at"),
    "wavelet": ("cycles", "phase", "of"),
}
_PERIODIC: Final = ("stretch", "at", "of")


def _waves_violations(document: Mapping[str, Any]) -> list[Violation]:
    waves = _listed(document, "waves")
    found = repeated_ids(waves, "waves")
    names = named(waves)
    sums = [i for i, w in enumerate(waves) if isinstance(w, dict) and w.get("shape") == "sum"]
    for index, wave in enumerate(waves):
        if not isinstance(wave, dict):
            continue
        at = ("waves", index)
        shape = str(wave.get("shape", "sine"))
        found += not_for(wave, at, _IDLE.get(shape, _PERIODIC), f"a {shape} does not take it")
        found += outside(wave, at, "cycles", 0.25, 40, "more cycles than that are a solid band")
        found += outside(wave, at, "amplitude", 0.02, 100, "it is a height beside the others'")
        found += outside(wave, at, "phase", -360, 360, "it is an angle in degrees")
        found += outside(wave, at, "stretch", 0.1, 1, "1 is as wide as the drawing holds")
        found += outside(wave, at, "at", 0.1, 0.9, "it is a share of the drawing's width")
        for place, name in enumerate(wave.get("of", []) if shape == "sum" else []):
            where = _pointer(*at, "of", place)
            if not isinstance(name, str):
                continue
            if name not in names:
                found.append(
                    Violation(where, f"no wave has the id {name!r}.{_did_you_mean(name, names)}")
                )
            elif names[name] in sums:
                found.append(Violation(where, "a sum adds waves, not another sum."))
        if shape == "sum" and len(waves) - len(sums) < 1:
            found.append(Violation(_pointer(*at, "shape"), "a sum needs other waves to add up."))
    if "relation" in document and not (sums and (sums[0] == 0 or sums[-1] == len(waves) - 1)):
        found.append(
            Violation(
                "/relation",
                "it names the arrow between a `sum` and its parts, which is drawn when the sum "
                "is the first wave or the last.",
            )
        )
    return found


def _waves_document(document: Mapping[str, Any]) -> Document:
    entries = document["waves"]
    names = named(entries)
    parts = tuple(i for i, entry in enumerate(entries) if entry.get("shape") != "sum")
    return Document(
        **common_fields(document),
        waves=Waves(
            relation=str(document.get("relation", "")),
            waves=tuple(
                Wave(
                    id=entry.get("id", ""),
                    text=entry.get("text", ""),
                    shape=entry.get("shape", "sine"),
                    cycles=float(entry.get("cycles", 1)),
                    amplitude=float(entry.get("amplitude", 1)),
                    phase=float(entry.get("phase", 0)),
                    stretch=float(entry.get("stretch", 1)),
                    at=float(entry.get("at", 0.5)),
                    of=(tuple(names[name] for name in entry["of"]) if entry.get("of") else parts)
                    if entry.get("shape") == "sum"
                    else (),
                )
                for entry in entries
            ),
        ),
    )
