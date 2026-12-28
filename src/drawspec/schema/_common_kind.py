"""What the maths kinds' checks share: their common fields, ranges, and refusals by name."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from drawspec.schema._checks import _figure, _is_number, _optional_number, _pointer
from drawspec.schema._model import Violation


def common_fields(document: Mapping[str, Any]) -> dict[str, Any]:
    """The `Document` fields every kind takes, as keyword arguments."""
    return {
        "kind": str(document["kind"]),
        "title": str(document.get("title", "")),
        "description": str(document.get("description", "")),
        "caption": str(document.get("caption", "")),
        "width": _optional_number(document.get("width")),
        "height": _optional_number(document.get("height")),
        "height_binding": bool(document.get("height_binding", False)),
        "theme": str(document.get("theme", "")),
    }


def refused(reasons: Mapping[str, str]) -> Callable[[Violation], Violation]:
    """A refusal hook that gives each field of `reasons` its reason."""

    def told(violation: Violation) -> Violation:
        name = violation.pointer.split("/")[-1]
        if name in reasons and "is not a known field" in violation.message:
            return Violation(violation.pointer, f"{name!r}: {reasons[name]}.")
        return violation

    return told


def outside(
    entry: Mapping[str, Any], at: Sequence[object], name: str, low: float, high: float, why: str
) -> list[Violation]:
    """A violation when `entry[name]` is a number outside `low` to `high`, both allowed."""
    value: Any = entry.get(name)
    if not _is_number(value) or low <= value <= high:
        return []
    return [
        Violation(
            _pointer(*at, name),
            f"{_figure(value)} is outside {_figure(low)} to {_figure(high)}: {why}.",
        )
    ]


def not_for(
    entry: Mapping[str, Any],
    at: Sequence[object],
    names: Sequence[str],
    what: str,
) -> list[Violation]:
    """A violation for each of `names` that `entry` carries: `what` says why it has no place."""
    return [
        Violation(_pointer(*at, name), f"{name!r} has no meaning here: {what}.")
        for name in names
        if name in entry
    ]


def repeated_ids(entries: Sequence[Any], *at: object) -> list[Violation]:
    """A violation for every `id` that an earlier entry already has."""
    seen: set[str] = set()
    found: list[Violation] = []
    for index, entry in enumerate(entries):
        identifier = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(identifier, str):
            continue
        if identifier in seen:
            found.append(Violation(_pointer(*at, index, "id"), f"duplicate id {identifier!r}"))
        seen.add(identifier)
    return found


def named(entries: Sequence[Any]) -> dict[str, int]:
    """Each entry's `id` and where it is."""
    return {
        entry["id"]: index
        for index, entry in enumerate(entries)
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }
