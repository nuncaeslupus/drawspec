"""Atheris coverage-guided fuzz harness (also detected by OpenSSF Scorecard).

Run: uv run --with atheris python fuzz/fuzz_document.py -atheris_runs=100000
The hypothesis tests in tests/ cover the same contract on every CI run.

Each input picks a bundled example and changes a few places in it, so the
fuzzer reaches the kind-specific passes that random JSON never gets to.
"""

import copy
import sys
from typing import Any

import atheris  # type: ignore[import-untyped, import-not-found, unused-ignore]

with atheris.instrument_imports():
    from mutations import CHANGES, check, mutate, paths

    from drawspec.examples import EXAMPLES

_KINDS = sorted(EXAMPLES)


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
        places = paths(document)
        path = places[fdp.ConsumeIntInRange(0, len(places) - 1)]
        change = CHANGES[fdp.ConsumeIntInRange(0, len(CHANGES) - 1)]
        mutate(document, path, change, fdp.ConsumeIntInRange(0, 2**16), _value(fdp))
        if change == "nest":
            break
    check(document)


if __name__ == "__main__":
    atheris.Setup(sys.argv, test_one_input)
    atheris.Fuzz()
