"""One drawspec fence: its options, and its drawing or the reason it has none.

Shared by every place a fence is drawn at build time: the Python-Markdown extension
(`drawspec.markdown`), the Sphinx extension (`drawspec.sphinx`) and the pandoc
filter (`drawspec.pandoc`). It imports none of them.
"""

from __future__ import annotations

import json
import shlex
from typing import Any

from drawspec.errors import DocumentError, DrawspecError
from drawspec.render import pinned, render_document
from drawspec.schema import parse_document
from drawspec.theme import confined_theme

__all__ = ["FenceError", "draw_fence", "fence_options", "render_fence"]

_TRUE = frozenset({"", "true", "yes", "1"})
_FALSE = frozenset({"false", "no", "0"})


class FenceError(DrawspecError):
    """A drawspec fence could not be drawn: where it is, and why."""


def fence_options(info: str) -> dict[str, Any]:
    """`theme=x items` → {"theme": "x", "items": True}; anything else is refused.

    `items="true"` is the same as `items`: superfences only reads `key="value"`.
    """
    options: dict[str, Any] = {}
    for word in shlex.split(info or ""):
        name, _, value = word.partition("=")
        if name == "items" and value.lower() in _TRUE | _FALSE:
            options["items"] = value.lower() in _TRUE
        elif name == "theme" and value:
            options["theme"] = value
        else:
            raise ValueError(
                f"unknown fence option {word!r} (expected theme=<name>, items or items=false)"
            )
    return options


def _reason(error: Exception) -> str:
    if isinstance(error, DocumentError) and error.violations:
        return "; ".join(str(violation) for violation in error.violations)
    return str(error)


def draw_fence(
    source: str,
    info: str = "",
    *,
    theme: str | None = None,
    items: bool = False,
    where: str = "",
    profile: str = "inline",
) -> str:
    """The SVG for one fence's body, or `FenceError`.

    `theme` and `items` are the defaults; the fence's own options win. A theme the
    fence or its document names is a bundled one or a file in the project (see
    `drawspec.theme.confined_theme`); the default may be any path.
    `where` (such as "docs/index.md:12") leads the error message. `profile` is
    "inline" for a drawing inside an HTML page, "standalone" for a file.
    """
    prefix = f"{where}: " if where else ""
    try:
        options = {"items": items, **fence_options(info)}
        document = json.loads(source)
        if not isinstance(document, dict):
            raise ValueError("a drawspec fence holds one JSON object")
        # A page is committed or published, so a sketch on it keeps one seed.
        parsed = pinned(parse_document(document))
        # What the page says is confined; the site's own default is its owner's word.
        named = confined_theme(options.get("theme")) or theme or confined_theme(parsed.theme)
        return render_document(parsed, named, profile, items=bool(options["items"]))
    except json.JSONDecodeError as error:
        raise FenceError(
            f"{prefix}the fence is not JSON: {error.msg}"
            f" (fence line {error.lineno}, column {error.colno})"
        ) from error
    except (DrawspecError, ValueError, OSError, RecursionError) as error:
        raise FenceError(f"{prefix}{_reason(error)}") from error


def render_fence(
    source: str,
    info: str = "",
    *,
    theme: str | None = None,
    items: bool = False,
    where: str = "",
) -> str:
    """The `<div class="drawspec">` with the fence's inline SVG, or `FenceError`."""
    svg = draw_fence(source, info, theme=theme, items=items, where=where)
    return f'<div class="drawspec">{svg}</div>'
