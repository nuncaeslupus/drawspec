"""Property-based fuzzing of the document loader and validator.

A drawspec document is untrusted input: whatever JSON arrives, `parse_document`
either builds a model or raises `DocumentError`, and `validate_document` returns
violations without raising. Mutating a valid bundled example one leaf at a time
reaches the deeper, kind-specific passes that random JSON rarely gets to.
"""

from __future__ import annotations

import contextlib
import copy
import json
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st
from mutations import CHANGES, check, mutate, paths

from drawspec.errors import DocumentError
from drawspec.examples import EXAMPLES
from drawspec.schema import parse_document, validate_document

_SETTINGS = settings(max_examples=200, deadline=None)

_leaf = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-(10**30), max_value=10**30),
    st.floats(allow_nan=True, allow_infinity=True),
    st.text(max_size=40),
)
_json = st.recursive(
    _leaf,
    lambda inner: st.one_of(
        st.lists(inner, max_size=5),
        st.dictionaries(st.text(max_size=12), inner, max_size=5),
    ),
    max_leaves=25,
)
_KINDS = sorted(EXAMPLES)


@st.composite
def _mutated(draw: st.DrawFn) -> dict[str, Any]:
    document = copy.deepcopy(dict(EXAMPLES[draw(st.sampled_from(_KINDS))]))
    for _ in range(draw(st.integers(min_value=1, max_value=3))):
        places = paths(document)
        if not places:
            break
        path = draw(st.sampled_from(places))
        parent: Any = document
        for step in path[:-1]:
            parent = parent[step]
        if draw(st.booleans()) and isinstance(parent, dict):
            del parent[path[-1]]
            continue
        change = draw(st.sampled_from(CHANGES))
        mutate(document, path, change, draw(st.integers(0, 2**16)), draw(_json))
        if change == "nest":
            break
    return document


@_SETTINGS
@given(_json)
def test_arbitrary_json_is_parsed_or_refused_with_a_document_error(value: Any) -> None:
    with contextlib.suppress(DocumentError):
        parse_document(value)


@_SETTINGS
@given(st.dictionaries(st.text(max_size=12), _json, max_size=6))
def test_validate_never_raises_on_an_arbitrary_mapping(value: dict[str, Any]) -> None:
    validate_document(value)


@_SETTINGS
@given(_mutated())
def test_a_mutated_example_is_refused_or_drawn_soon_as_loadable_svg(
    document: dict[str, Any],
) -> None:
    check(document)


@_SETTINGS
@given(st.text(max_size=200))
def test_text_that_is_not_json_is_a_decode_error_the_loader_reports(text: str) -> None:
    try:
        parsed = json.loads(text)
    except ValueError:
        return
    with contextlib.suppress(DocumentError):
        parse_document(parsed)
