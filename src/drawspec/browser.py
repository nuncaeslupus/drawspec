"""One JSON-in, JSON-out entry point for drawspec running in a browser.

**Who calls this.** The Web Worker behind `docs/playground/drawspec.js`, which
runs this package unchanged under Pyodide. Crossing the JavaScript boundary with
one string each way keeps the worker free of Python object proxies, and keeps
this module testable by the ordinary suite with no browser at all.

**Errors are data.** A refusal is a response, not an exception: the page marks
the line a pointer names, so `error` carries the same `violations` list the MCP
server returns, plus the first pointer on its own for a caller that wants one.
Only a bug in drawspec itself escapes as an exception.
"""

from __future__ import annotations

import json
import tomllib
import warnings
from typing import Any, Final

from drawspec.collapse import branches, collapse
from drawspec.deadline import within
from drawspec.emit import PROFILES
from drawspec.errors import DrawspecError
from drawspec.render import render, render_text
from drawspec.schema import parse_document
from drawspec.theme import Theme, load_theme

OUTPUTS = ("svg", "text")

#: How long one drawing may take. The page cannot be used while Python runs on it.
RENDER_SECONDS: Final = 15.0


class RequestError(DrawspecError):
    """The request itself, not the document in it, is malformed."""


def handle(request_json: str) -> str:
    """Render one request and return the response, both as JSON text.

    The request is `{"document": <JSON text or object>, "output": "svg" | "text",
    "theme": <bundled name>, "theme_toml": <TOML text>, "items": <bool>,
    "profile": "inline" | "standalone", "collapse": [<edge index>, ...]}`; only
    `document` is required. `collapse` folds those decision branches first (see
    `drawspec.collapse`), and an SVG response then lists every branch that can be
    folded under `branches`, as `{"index", "label"}`. `items` asks
    for the `data-ds-*` attributes, and `profile` picks the SVG profile, `inline` by
    default (see `drawspec.render`). The response holds exactly one of `svg`, `text` or `error`, and
    always `warnings`.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            with within(RENDER_SECONDS):
                body = _render(_parse_request(request_json))
        except DrawspecError as error:
            body = {"error": _error(error)}
    body["warnings"] = [str(w.message) for w in caught]
    return json.dumps(body, ensure_ascii=False)


def _parse_request(request_json: str) -> dict[str, Any]:
    try:
        request = json.loads(request_json)
    except (ValueError, RecursionError) as error:  # not JSON, too long a number, too deep
        raise RequestError(f"the request is not JSON: {error}") from None
    if not isinstance(request, dict) or "document" not in request:
        raise RequestError("the request must be an object with a `document`")
    output = request.get("output", "svg")
    if output not in OUTPUTS:
        raise RequestError(f"`output` must be one of {', '.join(OUTPUTS)}, not {output!r}")
    document = request["document"]
    if isinstance(document, str):
        try:
            document = json.loads(document)
        except json.JSONDecodeError as error:
            raise RequestError(
                f"the document is not JSON: {error.msg} (line {error.lineno}, column {error.colno})"
            ) from None
        except (ValueError, RecursionError) as error:
            raise RequestError(f"the document is not JSON: {error}") from None
    if not isinstance(request.get("items", False), bool):
        raise RequestError("`items` must be true or false")
    collapsed = request.get("collapse", [])
    if not isinstance(collapsed, list) or not all(
        isinstance(index, int) and not isinstance(index, bool) for index in collapsed
    ):
        raise RequestError("`collapse` must be a list of edge indexes")
    if request.get("profile", "inline") not in PROFILES:
        raise RequestError(f"`profile` must be one of {', '.join(PROFILES)}")
    request["document"] = document
    request["output"] = output
    return request


def _theme(request: dict[str, Any]) -> Theme | str | None:
    toml_text = request.get("theme_toml")
    if toml_text is not None and not isinstance(toml_text, str):
        raise RequestError("`theme_toml` must be TOML text")
    if toml_text:
        try:
            return load_theme(tomllib.loads(toml_text))
        except tomllib.TOMLDecodeError as error:
            raise RequestError(f"the theme is not TOML: {error}") from None
    name = request.get("theme")
    return name if isinstance(name, str) and name else None


def _render(request: dict[str, Any]) -> dict[str, Any]:
    document = request["document"]
    if not isinstance(document, dict):
        raise RequestError("the document must be a JSON object")
    if request["output"] == "text":
        return {"text": render_text(parse_document(document))}
    folded = document
    if request.get("collapse"):
        parse_document(document)  # folding assumes a valid document; this raises if not
        folded = collapse(document, request["collapse"])
    svg = render(
        folded,
        _theme(request),
        request.get("profile", "inline"),
        items=request.get("items", False),
    )
    return {"svg": svg, "branches": _branches(document)}


def _branches(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Every foldable branch, named by its label or else the step it leads to."""
    edges = document.get("edges", [])
    texts = {node.get("id"): node.get("text", node.get("id")) for node in document.get("nodes", [])}
    return [
        {"index": index, "label": edges[index].get("label") or texts.get(edges[index]["to"], "")}
        for index in branches(document)
    ]


def _error(error: DrawspecError) -> dict[str, Any]:
    violations = [
        {"pointer": v.pointer, "message": v.message} for v in getattr(error, "violations", ())
    ]
    if not violations:
        violations = [{"pointer": getattr(error, "pointer", ""), "message": str(error)}]
    return {
        "type": type(error).__name__,
        "message": str(error),
        "pointer": violations[0]["pointer"],
        "violations": violations,
    }
