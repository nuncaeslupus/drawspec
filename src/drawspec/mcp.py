"""drawspec as five MCP tools, so an agent's refusals arrive as data.

An agent writing a document today has to shell out to `drawspec validate`,
capture stderr, and read prose to find out that `/edges/2/to` names nothing.
Those refusals are the best thing this tool produces — located, complete, one
pass is one edit — and they arrive in the one shape a program cannot use.

**That is the whole reason this module exists.** Over MCP a refusal comes back
as `{"pointer": "/edges/0/to", "message": ...}` inside the agent's own loop, and
the write-validate-fix cycle closes without a shell in it.

Five tools, one per step of writing a document, and deliberately not more:

======================  ====================================================
``list_kinds``          every kind and what each is for
``get_example``         the smallest valid document of one kind
``get_schema``          one kind's fields, cut from the published schema
``validate_document``   would ``render_document`` refuse this, and where
``render_document``     the SVG, a PNG as an image block, or plain text
======================  ====================================================

**Nothing here paraphrases drawspec.** Every tool takes the document the CLI
takes and reports the violations :class:`~drawspec.schema.Violation` already
carries; `list_kinds` is `drawspec.examples.PURPOSE` verbatim, `get_example`
is `drawspec.examples.EXAMPLES` and `get_schema` a slice of the generated
schema. A layer that reworded the refusals would be a third description of the
format to keep in step with the schema and `AGENTS.md`, which is the drift this
project keeps designing out.

Run it with `python -m drawspec.mcp`, or as the `drawspec-mcp` script. It speaks
stdio, which is what every client supports; there is no HTTP transport because
nothing has asked for one.
"""

from __future__ import annotations

import base64
import json
import math
import os
from dataclasses import replace
from pathlib import Path
from typing import Any, Final

try:
    import anyio
    import mcp.types as types
    from mcp.server.lowlevel import Server
    from mcp.server.models import InitializationOptions
    from mcp.server.stdio import stdio_server
except ImportError as error:  # pragma: no cover - the extra is installed in CI
    # A client's configuration names `drawspec-mcp` before anything runs it, so
    # the person who sees this failure is the one who pasted the config and has
    # no reason to connect `No module named 'mcp'` to an extra they never chose.
    raise ImportError(
        "drawspec's MCP server needs its optional dependency: pip install 'drawspec[mcp]'"
    ) from error

from drawspec import __version__
from drawspec import theme as _theme_module
from drawspec.deadline import within
from drawspec.emit import PROFILES
from drawspec.errors import DrawspecError, ThemeError
from drawspec.examples import EXAMPLES, PURPOSE
from drawspec.export import BACKGROUNDS, DEFAULT_SCALE, MAX_SCALE, render_png
from drawspec.kinds import TEXT_KINDS
from drawspec.render import render_document, render_text, with_sketch
from drawspec.schema import KINDS, SCHEMA_ID, Document, build_schema, parse_document
from drawspec.textgrid import CHARSETS, DEFAULT_WIDTH, WIDE_WIDTH
from drawspec.theme import MAX_SEED

#: What every tool is handed. Spelled once because the document tools all take
#: the same thing: an agent that has learnt one call has learnt all of them.
_DOCUMENT: Final[dict[str, Any]] = {
    "type": "object",
    "description": (
        "A drawspec document as a JSON object (not a string or a path), e.g. "
        '`{"version": 1, "kind": "flow", "nodes": [...], "edges": [...]}`. '
        f"`list_kinds` names the {len(KINDS)} values `kind` may take, `get_example` returns "
        "the smallest valid document of one, and `get_schema` returns its fields (the whole "
        f"format is published at {SCHEMA_ID})."
    ),
}

#: The themes shipped inside the package, by the name `theme` accepts.
_BUNDLED_THEMES: Final[tuple[str, ...]] = tuple(
    sorted(path.stem for path in (Path(_theme_module.__file__).parent / "themes").glob("*.toml"))
)

_THEME: Final[dict[str, Any]] = {
    "type": "string",
    "description": (
        f"A bundled theme name ({', '.join(_BUNDLED_THEMES)}), e.g. `blueprint`. Omit for "
        "`default`. A server started with DRAWSPEC_THEME_DIR also accepts the name of a "
        "`.toml` file inside that directory; any other path is refused."
    ),
}

_KIND: Final[dict[str, Any]] = {
    "type": "string",
    "enum": list(KINDS),
    "description": "A diagram kind, exactly as `list_kinds` names it, e.g. `flow`.",
}

#: Every tool reads its arguments and writes nothing: calling one twice with the
#: same arguments returns the same answer and changes nothing anywhere.
_READ_ONLY: Final = types.ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)

#: What a refused call returns, in the description's words. One shape for every
#: tool, so a caller has one error path.
_REFUSAL_SHAPE: Final[str] = (
    "Refusals are error results with JSON text "
    '`{"ok": false, "error": "DocumentError", "message": "...", '
    '"violations": [{"pointer": "/edges/0/to", "message": "..."}]}`: '
    "`error` is e.g. `DocumentError` or `FitError`, `pointer` is RFC 6901 (empty for the "
    "whole document), and `violations` is never empty."
)


TOOLS: Final[tuple[types.Tool, ...]] = (
    types.Tool(
        name="list_kinds",
        title="List the diagram kinds",
        description=(
            f"List the vocabulary: all {len(KINDS)} values `kind` may take, each with a "
            "one-line purpose. Call it first, before choosing a kind — several kinds are not "
            "box-and-arrow diagrams and are easy to miss — then `get_example` for a starting "
            "document. No arguments. Static and local: no I/O, about 4 KB, the same "
            "answer every call, in a fixed order that keeps related kinds (graphs, grids, "
            "shapes, charts) adjacent."
        ),
        input_schema={"type": "object", "properties": {}},
        output_schema={
            "type": "object",
            "properties": {
                "kinds": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"kind": {"type": "string"}, "purpose": {"type": "string"}},
                        "required": ["kind", "purpose"],
                    },
                }
            },
            "required": ["kinds"],
        },
        annotations=_READ_ONLY,
    ),
    types.Tool(
        name="get_example",
        title="Get an example document of one kind",
        description=(
            "Get the smallest valid document of one kind, as JSON ready to edit: the fastest "
            "way to the right field names. `kind` is one exact value from `list_kinds`, e.g. "
            "`flow`. Use it after `list_kinds` has settled the kind, and `get_schema` only for "
            "a field the example leaves out. Static and local: the document `drawspec example "
            "<kind>` prints, under 1 KB, identical every call; it passes `validate_document` "
            "as is. An unknown kind is an error result naming `list_kinds`."
        ),
        input_schema={
            "type": "object",
            "properties": {"kind": _KIND},
            "required": ["kind"],
        },
        output_schema={"type": "object", "description": "A drawspec document."},
        annotations=_READ_ONLY,
    ),
    types.Tool(
        name="get_schema",
        title="Get the JSON Schema for one kind",
        description=(
            "Get the JSON Schema (draft 2020-12) for one kind's documents: every field it "
            "accepts, with types, limits and descriptions, plus only the shared `$defs` it "
            "refers to. `kind` is one value from `list_kinds`, e.g. `sequence`. Use it when "
            "`get_example` does not show a field you need. Items of the graph kinds, "
            "`sequence`, `mindmap` and `entities` take an optional `link` (http(s), "
            "relative or `#fragment`), drawn as a link. Local and deterministic: 3 to 13 KB "
            "per kind, cut from the ~150 KB published schema. Referential rules (unique ids, "
            "edges that land on real nodes) are beyond JSON Schema — `validate_document` "
            "checks those."
        ),
        input_schema={
            "type": "object",
            "properties": {"kind": _KIND},
            "required": ["kind"],
        },
        output_schema={"type": "object", "description": "A JSON Schema (draft 2020-12)."},
        annotations=_READ_ONLY,
    ),
    types.Tool(
        name="validate_document",
        title="Validate a drawspec document",
        description=(
            "Check whether `render_document` would refuse this document, and exactly where. "
            "It renders with the same `theme` and discards the drawing, so it passes only "
            "what draws; every violation comes back at once, so one pass is one edit. Call "
            "it while writing or editing; skip it when about to render anyway, since "
            "`render_document` refuses in the same shape. Local, deterministic, milliseconds. "
            + _REFUSAL_SHAPE
        ),
        input_schema={
            "type": "object",
            "properties": {"document": _DOCUMENT, "theme": _THEME},
            "required": ["document"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "ok": {"type": "boolean"},
                "kind": {"type": "string"},
                "message": {"type": "string"},
            },
            "required": ["ok", "kind", "message"],
        },
        annotations=_READ_ONLY,
    ),
    types.Tool(
        name="render_document",
        title="Render a drawspec document to SVG, PNG or text",
        description=(
            "Draw the document. Use it when it is ready to show; while still fixing errors, "
            "`validate_document` returns just the verdict. Returns one content block by "
            "`format`: `svg` (default) self-contained SVG text, safe inline in Markdown; "
            "`png` a base64 `image/png` block (needs the server's `drawspec[png]` extra, "
            "slowest); `text` plain text for a code block, only for kinds with a text form. "
            "`width`/`height` override the document's size; with `text`, `width` is cells per "
            "line and `height` and `theme` are ignored. A node or edge with a `link` is drawn "
            "as a link (`<a href>` in SVG, the URL after its words in text). "
            "Local, deterministic, writes nothing. " + _REFUSAL_SHAPE
        ),
        input_schema={
            "type": "object",
            "properties": {
                "document": _DOCUMENT,
                "theme": _THEME,
                "width": {
                    "type": "number",
                    "description": (
                        "Override the document's width, e.g. `640`. With format `text`, the "
                        f"most terminal cells a line may take (default {DEFAULT_WIDTH}, or "
                        f"{WIDE_WIDTH} for `automaton`, `lanes`, `sequence` and `timing`)."
                    ),
                },
                "height": {
                    "type": "number",
                    "description": "Override the document's height (ignored with format `text`).",
                },
                "format": {
                    "type": "string",
                    "enum": ["svg", "png", "text"],
                    "description": (
                        "svg (default), png, or text: the diagram as plain text for a code "
                        f"block or a terminal, for the kinds {', '.join(TEXT_KINDS)}."
                    ),
                },
                "charset": {
                    "type": "string",
                    "enum": list(CHARSETS),
                    "description": "text only: box-drawing characters, or ASCII only "
                    "(default unicode).",
                },
                "scale": {
                    "type": "number",
                    "exclusiveMinimum": 0,
                    "maximum": MAX_SCALE,
                    "description": f"png only: pixels per SVG unit (default {DEFAULT_SCALE:g}).",
                },
                "background": {
                    "type": "string",
                    "enum": list(BACKGROUNDS),
                    "description": "png only: the page the drawing is on (default light).",
                },
                "profile": {
                    "type": "string",
                    "enum": list(PROFILES),
                    "description": (
                        "svg only: `inline` (default) to paste into a Markdown or HTML page, "
                        "where the drawing takes the page's ink and follows dark mode; "
                        "`standalone` for a linked `.svg` or `<img>`, with the ink fixed, as "
                        "`drawspec build` writes for a README."
                    ),
                },
                "items": {
                    "type": "boolean",
                    "description": (
                        "svg only: tag each element drawn for a node or edge with `data-ds-*` "
                        "attributes, so a page script can highlight or step through it "
                        "(default false)."
                    ),
                },
                "sketch": {
                    "type": "boolean",
                    "description": (
                        "Draw it by hand: rough lines, painted fills, a handwritten face, "
                        "over any theme (default: the document's `sketch`, else the theme's)."
                    ),
                },
                "seed": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": MAX_SEED,
                    "description": (
                        "Fixes a sketch's wobble. Left out, each render is a fresh drawing "
                        "and the SVG root's `data-ds-seed` says which seed it used."
                    ),
                },
                "variants": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": (
                        "svg only: more themes for the same drawing, by the name a page "
                        'selects each with, e.g. `{"dark": "dark"}`, each a theme `theme` accepts. '
                        "The SVG "
                        "switches on an ancestor's `data-theme`, and `dark` also follows "
                        "`prefers-color-scheme`; `theme` is the base and answers to `light`. "
                        "A variant may change colours only."
                    ),
                },
            },
            "required": ["document"],
        },
        annotations=_READ_ONLY,
    ),
)


#: The most violations one refusal lists. A starting value: enough for an agent to fix
#: a round of edits, small enough that a 4000-entry document with bad references does
#: not answer with hundreds of kilobytes. The message says how many were left out.
MAX_REFUSAL_VIOLATIONS: Final = 50

#: How long one call may spend drawing. A tool call holds the server while it runs.
RENDER_SECONDS: Final = 10.0

#: Names a directory of `.toml` themes the server may load by file name, in addition to
#: the bundled ones. Unset means bundled themes only.
THEME_DIR_ENV: Final = "DRAWSPEC_THEME_DIR"


class _ArgumentError(Exception):
    """The call's arguments are wrong, as opposed to the document or drawspec."""

    def __init__(self, error: str, message: str) -> None:
        super().__init__(message)
        self.error = error


def _result(error: str, message: str, violations: list[dict[str, str]]) -> types.CallToolResult:
    body = {"ok": False, "error": error, "message": message, "violations": violations}
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(body, indent=2))], is_error=True
    )


def _refusal(error: DrawspecError) -> types.CallToolResult:
    """A drawspec failure as a result, in one shape whatever raised it.

    **The shape does not vary**, which is the point: `violations` is always a
    non-empty list, so a caller never has to branch on whether the failure
    happened to carry pointers. Only `DocumentError` does; a layout that will not
    fit, a theme that fails the greyscale invariant and an emitter refusal are
    all statements about the document as a whole, and RFC 6901 spells that as the
    empty pointer.

    A `DocumentError`'s own message already lists every violation, so `message` is
    a one-line summary and the list is sent once, as `violations`: deduplicated
    and capped at `MAX_REFUSAL_VIOLATIONS`, with the number left out stated.
    """
    seen: set[tuple[str, str]] = set()
    located: list[dict[str, str]] = []
    for violation in getattr(error, "violations", ()):
        key = (violation.pointer, violation.message)
        if key not in seen:
            seen.add(key)
            located.append({"pointer": key[0], "message": key[1]})
    if not located:
        pointer = getattr(error, "pointer", "")
        return _result(
            type(error).__name__, str(error), [{"pointer": pointer, "message": str(error)}]
        )
    omitted = len(located) - MAX_REFUSAL_VIOLATIONS
    noun = "problem" if len(located) == 1 else "problems"
    message = f"the document has {len(located)} {noun}; see `violations`"
    if omitted > 0:
        located = located[:MAX_REFUSAL_VIOLATIONS]
        message += f" (the first {MAX_REFUSAL_VIOLATIONS} are listed, {omitted} omitted)"
    return _result(type(error).__name__, message, located)


def _internal(error: Exception) -> types.CallToolResult:
    message = (
        f"internal error ({type(error).__name__}); this is a bug in drawspec, "
        "please report the document that caused it"
    )
    return _result("InternalError", message, [{"pointer": "", "message": message}])


def _theme(value: object) -> str | None:
    """A `theme` argument or a document's own `theme`, if this server may load it.

    Bundled names always. A file only by its name inside `DRAWSPEC_THEME_DIR`, when
    that is set. Everything else, a missing file included, is refused with one
    message, so a caller cannot use the server to find out which paths exist.
    """
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise _ArgumentError("InvalidArgument", "a theme is a name, as a string")
    if value in _BUNDLED_THEMES:
        return value
    directory = os.environ.get(THEME_DIR_ENV)
    if directory:
        root = Path(directory).resolve()
        candidate = (root / value).resolve()
        if candidate.suffix == ".toml" and candidate.parent == root and candidate.is_file():
            return str(candidate)
    raise ThemeError(
        f"theme {value[:60]!r} is not available here; this server accepts "
        f"{', '.join(_BUNDLED_THEMES)}"
    )


def _number(arguments: dict[str, Any], name: str) -> float | None:
    value = arguments.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _ArgumentError("InvalidArgument", f"`{name}` must be a number")
    if name in ("width", "height") and not 0 < value < math.inf:
        raise _ArgumentError("InvalidArgument", f"`{name}` must be greater than 0 and finite")
    return float(value)


def _document(arguments: dict[str, Any]) -> Document:
    """The `document` argument, parsed and validated.

    Raises:
        DrawspecError: with every violation, the way `parse_document` does.
    """
    if "document" not in arguments:
        raise _ArgumentError("MissingArgument", "'document' is required")
    document = parse_document(arguments["document"])
    return replace(document, theme=_theme(document.theme) or "")


def _validate(arguments: dict[str, Any]) -> dict[str, Any]:
    """Would `render` refuse this?

    It answers that question the only way it can be answered honestly — **by
    drawing the document and throwing the drawing away**. Checking a subset of
    what drawing checks is how a validator comes to pass a document the renderer
    then rejects, which costs the author a whole round of edits. This is the same
    reasoning, and the same call, as `drawspec validate`.
    """
    document = _document(arguments)
    render_document(document, _theme(arguments.get("theme")))
    return {"ok": True, "kind": document.kind, "message": f"a valid {document.kind} document"}


def _render(arguments: dict[str, Any]) -> str | bytes:
    """The SVG, or the PNG or the plain text when `format` asks for one.

    The overrides are applied to the *document*, before anything is drawn: width
    is an input to wrapping, to sizing and to the direction choice, so applying
    it afterwards would scale a picture that had already decided it fitted.
    """
    document = _document(arguments)
    output_format = arguments.get("format", "svg")
    if output_format not in ("svg", "png", "text"):
        raise _ArgumentError(
            "InvalidArgument", f"unknown format {str(output_format)[:20]!r}; use svg, png or text"
        )
    theme = _theme(arguments.get("theme"))
    variants = arguments.get("variants") or None
    if variants is not None:
        if not isinstance(variants, dict):
            raise _ArgumentError("InvalidArgument", "`variants` maps a name to a bundled theme")
        variants = {str(name): _theme(value) for name, value in variants.items()}
    if variants and arguments.get("format", "svg") != "svg":
        raise DrawspecError("`variants` applies to format svg only")
    items = arguments.get("items", False)
    if not isinstance(items, bool):
        raise _ArgumentError("InvalidArgument", "`items` must be true or false")
    if items and arguments.get("format", "svg") != "svg":
        raise DrawspecError("`items` applies to format svg only")
    profile = arguments.get("profile", "inline")
    if profile not in PROFILES:
        raise _ArgumentError(
            "InvalidArgument", f"`profile` is one of {', '.join(PROFILES)}, not {profile!r}"
        )
    if profile != "inline" and arguments.get("format", "svg") != "svg":
        raise DrawspecError("`profile` applies to format svg only")
    width, height = _number(arguments, "width"), _number(arguments, "height")
    if arguments.get("format") == "text":
        if width is not None and width != int(width):
            raise _ArgumentError("InvalidArgument", "with format `text`, `width` is whole columns")
        return render_text(
            document,
            width=None if width is None else int(width),
            charset=str(arguments.get("charset", "unicode")),
        )
    if width is not None:
        document = replace(document, width=width)
    if height is not None:
        document = replace(document, height=height)
    sketch, seed = arguments.get("sketch"), arguments.get("seed")
    if sketch is not None and not isinstance(sketch, bool):
        raise _ArgumentError("InvalidArgument", "`sketch` must be true or false")
    if seed is not None and (
        isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= MAX_SEED
    ):
        raise _ArgumentError("InvalidArgument", f"`seed` is a whole number from 0 to {MAX_SEED}")
    document = with_sketch(document, sketch, seed)
    if arguments.get("format", "svg") == "png":
        scale = _number(arguments, "scale")
        scale = DEFAULT_SCALE if scale is None else scale
        background = str(arguments.get("background", "light"))
        if not 0 < scale <= MAX_SCALE:
            raise _ArgumentError(
                "InvalidArgument", f"scale must be above 0 and at most {MAX_SCALE:g}"
            )
        if background not in BACKGROUNDS:
            raise _ArgumentError(
                "InvalidArgument",
                f"unknown background {background!r}; expected one of {', '.join(BACKGROUNDS)}",
            )
        return render_png(document, theme, scale=scale, background=background)
    return render_document(document, theme, profile, variants=variants, items=items)


def _kinds() -> dict[str, Any]:
    """The vocabulary, in `KINDS` order rather than alphabetically.

    That order groups the families — graph, grid, shape, chart — and a reader
    choosing between `flow` and `tree` is helped by their being adjacent.
    """
    return {"kinds": [{"kind": kind, "purpose": PURPOSE[kind]} for kind in KINDS]}


def _kind(arguments: dict[str, Any]) -> str:
    """The `kind` argument, checked: an unknown kind is the arguments' fault."""
    if "kind" not in arguments:
        raise _ArgumentError("MissingArgument", "'kind' is required")
    kind = str(arguments["kind"])
    if kind not in KINDS:
        raise _ArgumentError(
            "InvalidArgument", f"unknown kind {kind!r}; `list_kinds` names the {len(KINDS)} kinds"
        )
    return kind


def _example(arguments: dict[str, Any]) -> dict[str, Any]:
    """The smallest document of one kind — the same one `drawspec example` prints."""
    return dict(EXAMPLES[_kind(arguments)])


def _schema(arguments: dict[str, Any]) -> dict[str, Any]:
    """One kind's branch of the published schema, with only the definitions it uses.

    The whole schema is some two hundred thousand characters, most of it about
    kinds the caller is not writing. The branch is cut from the same generated
    schema the file is, so the two cannot disagree; the `$defs` it needs are
    followed transitively through `$ref`, since a definition may refer to another.
    """
    kind = _kind(arguments)
    full = build_schema()
    branch = next(v for v in full["oneOf"] if kind in v["properties"]["kind"]["enum"])
    branch = {**branch, "properties": {**branch["properties"], "kind": {"const": kind}}}
    branch.pop("title", None)
    definitions: dict[str, Any] = full["$defs"]
    needed: dict[str, Any] = {}
    pending = _refs(branch)
    while pending:
        name = pending.pop()
        if name not in needed:
            needed[name] = definitions[name]
            pending |= _refs(definitions[name])
    schema = {
        "$schema": full["$schema"],
        "$id": SCHEMA_ID,
        "title": f"drawspec {kind} document",
        "description": full["description"],
        **branch,
    }
    if needed:
        schema["$defs"] = dict(sorted(needed.items()))
    return schema


def _refs(node: object) -> set[str]:
    """The `$defs` names a schema fragment refers to, directly."""
    if isinstance(node, dict):
        found = set()
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            found.add(ref.removeprefix("#/$defs/"))
        for value in node.values():
            found |= _refs(value)
        return found
    if isinstance(node, list):
        return set().union(*(_refs(item) for item in node)) if node else set()
    return set()


def _image(png: bytes) -> types.CallToolResult:
    data = base64.b64encode(png).decode("ascii")
    return types.CallToolResult(
        content=[types.ImageContent(type="image", data=data, mime_type="image/png")]
    )


def _text(payload: object) -> types.CallToolResult:
    if isinstance(payload, str):
        return types.CallToolResult(content=[types.TextContent(type="text", text=payload)])
    # A JSON answer goes out twice: as text for clients that read only content,
    # and as structured content matching the tool's `output_schema`.
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, indent=2))],
        structured_content=payload if isinstance(payload, dict) else None,
    )


async def _on_list_tools(
    context: object, params: types.PaginatedRequestParams | None
) -> types.ListToolsResult:
    return types.ListToolsResult(tools=list(TOOLS))


async def _on_call_tool(
    context: object, params: types.CallToolRequestParams
) -> types.CallToolResult:
    """Dispatch, and turn a drawspec refusal into a result rather than a crash.

    **A refused document is an outcome, not a transport failure.** Letting the
    exception escape would hand the agent a protocol-level error whose text it
    would have to scrape — the exact thing this server exists to stop. So every
    `DrawspecError` comes back as `isError` with the located violations in the
    body, and a genuine bug in drawspec comes back as an `InternalError` result.
    """
    arguments = dict(params.arguments or {})
    try:
        if params.name == "validate_document":
            with within(RENDER_SECONDS):
                return _text(_validate(arguments))
        if params.name == "render_document":
            with within(RENDER_SECONDS):
                rendered = _render(arguments)
            return _image(rendered) if isinstance(rendered, bytes) else _text(rendered)
        if params.name == "list_kinds":
            return _text(_kinds())
        if params.name == "get_example":
            return _text(_example(arguments))
        if params.name == "get_schema":
            return _text(_schema(arguments))
    except DrawspecError as error:
        return _refusal(error)
    except _ArgumentError as error:
        return _result(error.error, str(error), [{"pointer": "", "message": str(error)}])
    except Exception as error:
        # A bug in drawspec is still a tool result, never a protocol error. Only the
        # type is sent: the text of an internal error can carry paths and values.
        return _internal(error)

    known = ", ".join(tool.name for tool in TOOLS)
    return types.CallToolResult(
        content=[
            types.TextContent(type="text", text=f"unknown tool {params.name!r}. Known: {known}.")
        ],
        is_error=True,
    )


def build_server() -> Server[None]:
    """The server, assembled but not running — so a test can inspect it."""
    return Server(
        "drawspec",
        version=__version__,
        title="drawspec",
        instructions=(
            "Write what a diagram means — nodes, edges, labels, and a semantic role for each — "
            "and drawspec decides every coordinate. Call `list_kinds` to choose a kind, "
            "`get_example` for a starting document (`get_schema` for every field), "
            "`validate_document` while writing (its violations are located by JSON pointer), "
            f"and `render_document` for the SVG. The document format is published at {SCHEMA_ID}."
        ),
        on_list_tools=_on_list_tools,
        on_call_tool=_on_call_tool,
    )


async def serve() -> None:
    """Serve over stdio until the client goes away."""
    server = build_server()
    options: InitializationOptions = server.create_initialization_options()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, options)


def main() -> None:
    """The `drawspec-mcp` script, and `python -m drawspec.mcp`."""
    anyio.run(serve)


if __name__ == "__main__":
    main()
