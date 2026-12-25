"""The limits every document has, whatever its kind, checked before any kind's own pass.

A kind's budget says what a reader can take in, and its message says what to do about
it. These are far past any of them: they stop what no kind was asked about, so a kind
that forgets a bound is still bounded, and the recursive passes after this one can
assume a document of ordinary depth.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import Violation, _escape

#: How deep lists and objects may nest. The deepest a kind allows is a railroad's.
MAX_DEPTH: Final = 40

#: How many values a document may hold in all: every list, object, string and number.
#: A chart's data is the only thing that comes near it.
MAX_VALUES: Final = 20_000

#: How many characters a document's strings may hold together.
MAX_TOTAL_TEXT: Final = 100_000


def limit_violation(document: Mapping[str, Any]) -> Violation | None:
    """The first of the general limits `document` breaks, found without recursion."""
    values = text = 0
    stack: list[tuple[object, str, int]] = [(document, "", 1)]
    while stack:
        value, pointer, depth = stack.pop()
        values += 1
        if values > MAX_VALUES:
            return Violation(
                "",
                f"holds more than {MAX_VALUES} values, more than any one diagram can show. "
                f"Split it, or thin out the data it plots.",
            )
        if isinstance(value, str):
            text += len(value)
            if text > MAX_TOTAL_TEXT:
                return Violation(
                    "",
                    f"holds more than {MAX_TOTAL_TEXT} characters of text in all. Shorten the "
                    f"labels; words this many belong in the prose around the diagram.",
                )
        elif isinstance(value, dict | list):
            if depth > MAX_DEPTH:
                return Violation(
                    pointer,
                    f"is nested {depth} levels deep, past the {MAX_DEPTH} a document may have. "
                    f"Split the inner part into a diagram of its own.",
                )
            items = value.items() if isinstance(value, dict) else enumerate(value)
            stack.extend(
                (child, f"{pointer}/{_escape(str(key))}", depth + 1) for key, child in items
            )
    return None
