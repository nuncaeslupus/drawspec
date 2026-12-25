"""What the fuzzers do to a bundled example, shared by atheris and hypothesis.

Each input is a valid document with a few places changed, so it reaches the passes that
random JSON never gets to. A caller picks the place, the change and a number; this
applies it. `nest` goes last: nothing here can walk what it makes.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Final
from xml.etree import ElementTree

from drawspec.deadline import within
from drawspec.errors import DeadlineError, DrawspecError
from drawspec.render import render
from drawspec.schema import validate_document

#: Numbers at the edges of what a float or an index can hold.
EXTREMES: Final = (0, -1, 1e-308, 1e-12, 1e-9, 1e9, 1e12, 1e308, 2**31, 2**53)

#: The changes `mutate` knows besides putting a given value in.
CHANGES: Final = ("value", "repeat", "swap", "long", "extreme", "nest")

#: What one drawing may take before the fuzzer calls it a hang.
SECONDS: Final = 15.0

_NOT_FINITE: Final = re.compile(r"(?<![\w.])-?(?:inf|nan)(?![\w.])")
_NUMERIC: Final = ("x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry", "d", "points")

Path = tuple[str | int, ...]


def paths(node: Any, prefix: Path = ()) -> list[Path]:
    """Every place in `node` that can be changed."""
    found: list[Path] = [prefix] if prefix else []
    items: Any = ()
    if isinstance(node, dict):
        items = node.items()
    elif isinstance(node, list):
        items = enumerate(node)
    for key, value in items:
        found += paths(value, (*prefix, key))
    return found


def mutate(document: dict[str, Any], path: Path, change: str, number: int, value: Any) -> None:
    """Change the place at `path` in `document`; `number` (0 up) sizes or picks the change."""
    *way, last = path
    parent: Any = document
    for step in way:
        parent = parent[step]
    if change == "value":
        parent[last] = value
    elif change == "repeat" and isinstance(parent, list):
        parent += [copy.deepcopy(parent[int(last)]) for _ in range(1 + number % 300)]
    elif change == "swap":
        strings = [text for text in _strings(document) if text != parent[last]]
        if strings:
            parent[last] = strings[number % len(strings)]
    elif change == "long":
        word = ("x ", "word ", "longer-word/with_breaks ", "W")[number % 4]
        parent[last] = (word * 2000)[: 1000 + number % 1001].strip()
    elif change == "extreme":
        parent[last] = EXTREMES[number % len(EXTREMES)]
    elif change == "nest":
        for _ in range(number % 3000):
            parent[last] = [parent[last]]


def _strings(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    children = node.values() if isinstance(node, dict) else node if isinstance(node, list) else ()
    return [text for child in children for text in _strings(child)]


def check(document: dict[str, Any]) -> None:
    """The contract: a document is refused, or drawn soon as SVG a reader can load."""
    violations = validate_document(document)
    try:
        with within(SECONDS):
            svg = render(document)
    except DeadlineError:
        raise
    except DrawspecError:
        return
    assert not violations, "a document with violations was drawn"  # noqa: S101 - a fuzzer
    for element in ElementTree.fromstring(svg).iter():  # noqa: S314 - our own output
        for name in ("viewBox", "width", "height", "transform", *_NUMERIC):
            assert not _NOT_FINITE.search(element.get(name, "")), f"{name} is not finite"  # noqa: S101
