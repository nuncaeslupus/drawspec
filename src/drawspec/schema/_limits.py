"""The limits every document has, whatever its kind, checked before any kind's own pass.

A kind's budget says what a reader can take in, and its message says what to do about
it. These are far past any of them: they stop what no kind was asked about, so a kind
that forgets a bound is still bounded, and the recursive passes after this one can
assume a document of ordinary depth.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any, Final

from drawspec.schema._checks import Violation, _escape

#: How deep lists and objects may nest. The deepest a kind allows is a railroad's.
MAX_DEPTH: Final = 40

#: How many values a document may hold in all: every list, object, string and number.
#: A chart's data is the only thing that comes near it.
MAX_VALUES: Final = 20_000

#: How many characters a document's strings and field names may hold together.
MAX_TOTAL_TEXT: Final = 100_000


def limit_violation(document: Mapping[str, Any]) -> Violation | None:
    """The first of the general limits `document` breaks, found without recursion."""
    values = text = 0
    # One iterator per level, and the keys that led there: a pointer is written only for
    # the violation, since one per pending value would cost more than the document does.
    levels = [_children(document)]
    keys: list[object] = []
    while levels:
        key, value = next(levels[-1], (None, None))
        if key is None:
            levels.pop()
            if keys:
                keys.pop()
            continue
        values += 1
        text += len(key) if isinstance(key, str) else 0
        text += len(value) if isinstance(value, str) else 0
        if values > MAX_VALUES:
            return Violation(
                "",
                f"holds more than {MAX_VALUES} values, more than any one diagram can show. "
                f"Split it, or thin out the data it plots.",
            )
        if text > MAX_TOTAL_TEXT:
            return Violation(
                "",
                f"holds more than {MAX_TOTAL_TEXT} characters of text in all. Shorten the "
                f"labels; words this many belong in the prose around the diagram.",
            )
        if isinstance(value, dict | list):
            keys.append(key)
            if len(keys) >= MAX_DEPTH:
                return Violation(
                    "".join(f"/{_escape(str(step))}" for step in keys),
                    f"is nested {len(keys) + 1} levels deep, past the {MAX_DEPTH} a document may "
                    f"have. Split the inner part into a diagram of its own.",
                )
            levels.append(_children(value))
    return None


def _children(value: Mapping[str, Any] | list[Any]) -> Iterator[tuple[object, object]]:
    return iter(enumerate(value) if isinstance(value, list) else value.items())
