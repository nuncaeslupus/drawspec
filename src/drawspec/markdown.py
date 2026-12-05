"""Python-Markdown extension: a ` ```drawspec ` fence becomes its drawing, inline.

    import markdown
    html = markdown.markdown(text, extensions=["drawspec.markdown"])

The fence holds one drawspec document as JSON. Its info string may carry options:
`theme=<name or file>` and `items` (the phase-2 `data-ds-*` tags). The drawing is
`render(document, profile="inline")`, byte for byte, inside
`<div class="drawspec">`: inline SVG follows the page's ink into dark mode and its
ids are content digests, so many drawings share a page.

A fence drawspec refuses raises `FenceError` with the fence's line and every
violation's pointer, which stops a site build where the mistake is. With
`on_error="warn"` the fence becomes the message in `<pre class="drawspec-error">`
and the failure is logged instead.

Fences nested in lists or admonitions are reached through
`pymdownx.superfences`: register `fence` as a custom fence (see docs/guide.md).
The MkDocs plugin (`drawspec.mkdocs`) does both for a site.
"""

from __future__ import annotations

import html
import json
import logging
import re
import shlex
from typing import Any

from markdown import Extension, Markdown
from markdown.preprocessors import Preprocessor

from drawspec.errors import DocumentError, DrawspecError
from drawspec.render import render

__all__ = [
    "DrawspecExtension",
    "FenceError",
    "fence",
    "makeExtension",
    "render_fence",
    "validator",
]

LOG = logging.getLogger("drawspec.markdown")

ON_ERROR = ("raise", "warn")

# A fence of three or more backticks or tildes, "drawspec" and an optional info
# string; the closing fence is the same character, at least as long.
_OPEN = re.compile(r"^(?P<indent> {0,3})(?P<fence>`{3,}|~{3,})\s*drawspec(?:\s+(?P<info>.*?))?\s*$")


_TRUE = frozenset({"", "true", "yes", "1"})
_FALSE = frozenset({"false", "no", "0"})

_ANY = re.compile(r"^ {0,3}(?P<fence>`{3,}|~{3,})(?P<rest>.*)$")


class FenceError(DrawspecError):
    """A drawspec fence could not be drawn: where it is, and why."""


def _options(info: str) -> dict[str, Any]:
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


def render_fence(
    source: str,
    info: str = "",
    *,
    theme: str | None = None,
    items: bool = False,
    where: str = "",
) -> str:
    """The `<div class="drawspec">` for one fence's body, or `FenceError`.

    `theme` and `items` are the defaults; the fence's own options win.
    `where` (such as "docs/index.md:12") leads the error message.
    """
    prefix = f"{where}: " if where else ""
    try:
        options = {"theme": theme, "items": items, **_options(info)}
        document = json.loads(source)
        if not isinstance(document, dict):
            raise ValueError("a drawspec fence holds one JSON object")
        svg = render(document, options["theme"], "inline", items=bool(options["items"]))
    except json.JSONDecodeError as error:
        raise FenceError(
            f"{prefix}the fence is not JSON: {error.msg}"
            f" (fence line {error.lineno}, column {error.colno})"
        ) from error
    except (DrawspecError, ValueError, OSError) as error:
        raise FenceError(f"{prefix}{_reason(error)}") from error
    return f'<div class="drawspec">{svg}</div>'


def _failed(error: FenceError, on_error: str) -> str:
    if on_error != "warn":
        raise error
    LOG.warning("%s", error)
    return f'<pre class="drawspec-error">{html.escape(str(error))}</pre>'


class _FencePreprocessor(Preprocessor):
    """Replaces each top-level drawspec fence with its stashed drawing."""

    def __init__(self, md: Markdown, config: dict[str, Any]) -> None:
        super().__init__(md)
        self.config = config

    def run(self, lines: list[str]) -> list[str]:
        out: list[str] = []
        index = 0
        while index < len(lines):
            other = _ANY.match(lines[index])
            if other is None or (other["fence"][0] == "`" and "`" in other["rest"]):
                # Not a fence; a backtick in a backtick opener's info string makes
                # the line an inline code span, as CommonMark says.
                out.append(lines[index])
                index += 1
                continue
            fence = other["fence"]
            closing = re.compile(rf"^ {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}\s*$")
            end = next(
                (at for at in range(index + 1, len(lines)) if closing.match(lines[at])),
                len(lines),
            )
            opened = _OPEN.match(lines[index])
            if opened is None:
                # Another language's fence, perhaps quoting a drawspec one: kept whole.
                out.extend(lines[index : end + 1])
                index = end + 1
                continue
            line = index + 1 + int(self.config["offset"])
            where = f"{self.config['source'] or '<markdown>'}:{line}"
            body = "\n".join(lines[index + 1 : end])
            try:
                drawn = render_fence(
                    body,
                    opened["info"] or "",
                    theme=self.config["theme"] or None,
                    items=bool(self.config["items"]),
                    where=where,
                )
            except FenceError as error:
                drawn = _failed(error, self.config["on_error"])
            out.extend(["", self.md.htmlStash.store(drawn), ""])
            index = end + 1
        return out


class DrawspecExtension(Extension):
    """Registers the fence preprocessor ahead of `fenced_code` and superfences."""

    def __init__(self, **kwargs: Any) -> None:
        self.config = {
            "theme": ["", "a bundled theme name or theme file for every fence"],
            "items": [False, "write the data-ds-* item tags on every drawing"],
            "on_error": ["raise", "raise (stop the build) or warn (draw the message)"],
            "source": ["", "the file name errors are reported against"],
            "offset": [0, "lines removed before the text (front matter), for error lines"],
        }
        super().__init__(**kwargs)
        if self.getConfig("on_error") not in ON_ERROR:
            raise ValueError(f"on_error must be one of {ON_ERROR}")

    def extendMarkdown(self, md: Markdown) -> None:
        # fenced_code and superfences register at 25; ours must see the fence first.
        # Nested fences (superfences' `fence`) read the same defaults from here.
        md.drawspec_config = self.getConfigs()  # type: ignore[attr-defined]
        md.preprocessors.register(_FencePreprocessor(md, self.getConfigs()), "drawspec", 30)


def makeExtension(**kwargs: Any) -> DrawspecExtension:
    return DrawspecExtension(**kwargs)


def fence(
    source: str,
    language: str,
    css_class: str,
    options: dict[str, Any],
    md: Markdown,
    **kwargs: Any,
) -> str:
    """A `pymdownx.superfences` custom-fence formatter, for nested fences.

    Register with `name: drawspec`, `class: drawspec`,
    `format: !!python/name:drawspec.markdown.fence` and
    `validator: !!python/name:drawspec.markdown.validator`. The `theme` and
    `items` defaults come from `drawspec.markdown` (or the MkDocs plugin) when it
    is loaded too. Errors always raise, as `SuperFencesException`, the one
    exception superfences lets through: it has no warning channel.
    """
    from pymdownx.superfences import SuperFencesException

    del language, css_class, kwargs
    defaults = getattr(md, "drawspec_config", {})
    info = " ".join(f"{key}={shlex.quote(str(value))}" for key, value in options.items())
    try:
        return render_fence(
            source, info, theme=defaults.get("theme") or None, items=bool(defaults.get("items"))
        )
    except FenceError as error:
        raise SuperFencesException(str(error)) from error


def validator(
    language: str,
    inputs: dict[str, str],
    options: dict[str, Any],
    attrs: dict[str, Any],
    md: Markdown,
) -> bool:
    """The superfences validator for `fence`: passes `theme=` and `items` through.

    Any other option is refused with `SuperFencesException`, as the top-level
    fence refuses it, rather than letting another formatter take the fence.
    """
    from pymdownx.superfences import SuperFencesException

    del language, attrs, md
    for key, value in inputs.items():
        if key not in ("theme", "items"):
            raise SuperFencesException(
                f"unknown drawspec fence option {key!r} (expected theme=, items)"
            )
        # A bare `items` arrives as items="items".
        options[key] = "true" if key == "items" and value in ("", "items") else value
    return True
