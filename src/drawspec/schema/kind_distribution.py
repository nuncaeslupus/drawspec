"""The `distribution` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import _did_you_mean, _is_number, _listed, _optional_number, _pointer
from drawspec.schema._common_kind import (
    common_fields,
    named,
    not_for,
    outside,
    refused,
    repeated_ids,
)
from drawspec.schema._maths import Density, DensityMark, DensityRegion, Distribution
from drawspec.schema._model import Document, Violation

DISTRIBUTION_REFUSED: Final = {
    "axes": "a density has one labelled axis, `axis`; its height is computed and carries no scale",
    "bins": "a histogram of measured data is a `chart` of bars; this draws a named density",
    "data": "this draws a named density, not a sample; counts you know are a `chart` of bars",
    "sigma": "say `sd`, the standard deviation",
    "std": "say `sd`, the standard deviation",
    "variance": "say `sd`, the standard deviation: the square root of the variance",
}

_distribution_refusal = refused(DISTRIBUTION_REFUSED)

#: What each shape is said by: the fields it needs.
DENSITY_FIELDS: Final = {
    "normal": ("mean", "sd"),
    "exponential": ("mean",),
    "uniform": ("from", "to"),
    "beta": ("a", "b"),
}


def _distribution_violations(document: Mapping[str, Any]) -> list[Violation]:
    curves = _listed(document, "curves")
    found = repeated_ids(curves, "curves")
    for name in ("regions", "marks"):
        found += repeated_ids(_listed(document, name), name)
    names = named(curves)
    for index, curve in enumerate(curves):
        if not isinstance(curve, dict):
            continue
        at = ("curves", index)
        shape = str(curve.get("shape", "normal"))
        needs = DENSITY_FIELDS.get(shape, ())
        found += [
            Violation(_pointer(*at, name), f"a {shape} density needs its {name!r}.")
            for name in needs
            if name not in curve
        ]
        every = {name for fields in DENSITY_FIELDS.values() for name in fields}
        idle = sorted(every - set(needs))
        found += not_for(curve, at, idle, f"a {shape} density is said by {', '.join(needs)}")
        for name in ("a", "b"):
            found += outside(curve, at, name, 1, 500, "below 1 a beta runs off the page at an end")
        if shape == "exponential" and _is_number(curve.get("mean")) and curve["mean"] <= 0:
            found.append(Violation(_pointer(*at, "mean"), "must be greater than 0."))
        found += _backwards(curve, at)
    for index, region in enumerate(_listed(document, "regions")):
        if not isinstance(region, dict):
            continue
        at = ("regions", index)
        curve_id: Any = region.get("of")
        if isinstance(curve_id, str) and curve_id not in names:
            found.append(
                Violation(
                    _pointer(*at, "of"),
                    f"no curve has the id {curve_id!r}.{_did_you_mean(curve_id, names)}",
                )
            )
        if curve_id is None and len(curves) > 1:
            found.append(
                Violation(_pointer(*at, "of"), "say which curve it is under: there are several.")
            )
        found += _backwards(region, at)
    if isinstance(document.get("axis"), dict):
        found += _backwards(document["axis"], ("axis",), "min", "max")
    return found


def _backwards(
    entry: Mapping[str, Any], at: tuple[object, ...], low: str = "from", high: str = "to"
) -> list[Violation]:
    first: Any = entry.get(low)
    last: Any = entry.get(high)
    if _is_number(first) and _is_number(last) and first >= last:
        return [Violation(_pointer(*at, high), f"must be greater than {low!r}, {first:g}.")]
    return []


def _distribution_document(document: Mapping[str, Any]) -> Document:
    entries = document["curves"]
    names = named(entries)
    axis = document.get("axis", {})
    return Document(
        **common_fields(document),
        distribution=Distribution(
            label=str(axis.get("label", "")),
            low=_optional_number(axis.get("min")),
            high=_optional_number(axis.get("max")),
            curves=tuple(
                Density(
                    id=entry.get("id", ""),
                    text=entry.get("text", ""),
                    shape=entry.get("shape", "normal"),
                    mean=float(entry.get("mean", 0)),
                    sd=float(entry.get("sd", 1)),
                    low=float(entry.get("from", 0)),
                    high=float(entry.get("to", 1)),
                    a=float(entry.get("a", 1)),
                    b=float(entry.get("b", 1)),
                )
                for entry in entries
            ),
            regions=tuple(
                DensityRegion(
                    of=names[entry["of"]] if "of" in entry else 0,
                    low=_optional_number(entry.get("from")),
                    high=_optional_number(entry.get("to")),
                    text=entry.get("text", ""),
                    id=entry.get("id", ""),
                )
                for entry in document.get("regions", ())
            ),
            marks=tuple(
                DensityMark(
                    at=float(entry["at"]), text=entry.get("text", ""), id=entry.get("id", "")
                )
                for entry in document.get("marks", ())
            ),
        ),
    )
