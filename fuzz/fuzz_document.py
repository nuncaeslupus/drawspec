"""Atheris coverage-guided fuzz harness (also detected by OpenSSF Scorecard).

Run: uv run --with atheris python fuzz/fuzz_document.py -atheris_runs=100000
The hypothesis tests in tests/ cover the same contract on every CI run.

Each input picks a bundled example and overwrites a few of its leaves, so the
fuzzer reaches the kind-specific passes that random JSON never gets to.
"""

import contextlib
import copy
import sys
from typing import Any

import atheris  # type: ignore[import-untyped, import-not-found, unused-ignore]

with atheris.instrument_imports():
    from drawspec.errors import DrawspecError
    from drawspec.examples import EXAMPLES
    from drawspec.render import render
    from drawspec.schema import parse_document, validate_document

_KINDS = sorted(EXAMPLES)


def _paths(node: Any, prefix: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    found = [prefix] if prefix else []
    items = (
        node.items()
        if isinstance(node, dict)
        else enumerate(node)
        if isinstance(node, list)
        else ()
    )
    for key, value in items:
        found += _paths(value, (*prefix, key))
    return found


def _value(fdp: atheris.FuzzedDataProvider) -> Any:
    pick = fdp.ConsumeIntInRange(0, 6)
    return [
        None,
        fdp.ConsumeBool(),
        fdp.ConsumeInt(8),
        fdp.ConsumeRegularFloat(),
        fdp.ConsumeUnicodeNoSurrogates(40),
        [],
        {},
    ][pick]


def test_one_input(data: bytes) -> None:
    fdp = atheris.FuzzedDataProvider(data)
    document = copy.deepcopy(dict(EXAMPLES[_KINDS[fdp.ConsumeIntInRange(0, len(_KINDS) - 1)]]))
    for _ in range(fdp.ConsumeIntInRange(1, 3)):
        paths = _paths(document)
        *parent_path, key = paths[fdp.ConsumeIntInRange(0, len(paths) - 1)]
        parent: Any = document
        for step in parent_path:
            parent = parent[step]
        parent[key] = _value(fdp)
    if validate_document(document):
        return
    with contextlib.suppress(DrawspecError):
        parse_document(document)
        render(document)


if __name__ == "__main__":
    atheris.Setup(sys.argv, test_one_input)
    atheris.Fuzz()
