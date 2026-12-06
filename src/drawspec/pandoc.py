"""pandoc JSON filter: a ` ```drawspec ` code block becomes its drawing.

    pandoc notes.md --filter drawspec-pandoc -o notes.html
    pandoc notes.md --filter drawspec-pandoc -o notes.pdf

The block holds one drawspec document as JSON; `theme=<name>` and `items` may
follow as attributes (` ```{.drawspec theme=blueprint items=true} `). For an HTML
target (html, html5, epub, revealjs and the like) the block becomes inline SVG in
`<div class="drawspec">`, as the Markdown extension writes it. For any other
target (PDF, Word, ...) the standalone SVG is written to `drawspec-svg/` (or
`$DRAWSPEC_PANDOC_DIR`) and the block becomes an image of it; pandoc converts SVG
for PDF with `rsvg-convert`.

A block drawspec refuses stops the conversion with its reason on stderr. Blocks
nested in lists, quotes or divs are reached too. No dependency beyond drawspec:
the filter reads and writes pandoc's JSON AST itself.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

from drawspec.fence import FenceError, draw_fence

__all__ = ["HTML_FORMATS", "filter_document", "main"]

# Targets that take raw HTML, so the drawing can be inline SVG.
HTML_FORMATS = frozenset(
    {
        "html",
        "html4",
        "html5",
        "epub",
        "epub2",
        "epub3",
        "revealjs",
        "slidy",
        "s5",
        "slideous",
        "dzslides",
        "chunkedhtml",
        "markdown",
        "gfm",
        "commonmark_x",
    }
)


def _info(attributes: list[list[str]]) -> str:
    return " ".join(f"{key}={value}" for key, value in attributes)


def _drawn(block: dict[str, Any], target: str, outdir: Path, count: int) -> dict[str, Any]:
    (identifier, _classes, attributes), source = block["c"]
    where = f"drawspec block {count}" + (f" (#{identifier})" if identifier else "")
    info = _info(attributes)
    if target in HTML_FORMATS:
        svg = draw_fence(source, info, where=where)
        return {"t": "RawBlock", "c": ["html", f'<div class="drawspec">{svg}</div>']}
    svg = draw_fence(source, info, where=where, profile="standalone")
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"{hashlib.sha256(svg.encode()).hexdigest()[:16]}.svg"
    path.write_text(svg, encoding="utf-8")
    image = {"t": "Image", "c": [[identifier, [], []], [], [path.as_posix(), ""]]}
    return {"t": "Para", "c": [image]}


def filter_document(ast: dict[str, Any], target: str, outdir: Path) -> dict[str, Any]:
    """`ast` with every drawspec code block replaced; raises `FenceError`."""
    count = 0

    def walk(node: Any) -> Any:
        nonlocal count
        if isinstance(node, list):
            return [walk(child) for child in node]
        if not isinstance(node, dict):
            return node
        if node.get("t") == "CodeBlock" and "drawspec" in node["c"][0][1]:
            count += 1
            return _drawn(node, target, outdir, count)
        return {key: walk(value) for key, value in node.items()}

    return walk(ast)  # type: ignore[no-any-return]


def main(argv: list[str] | None = None) -> int:
    """pandoc runs a filter with the target format as its first argument."""
    args = sys.argv[1:] if argv is None else argv
    target = (args[0] if args else "html").split("+")[0].split("-")[0]
    outdir = Path(os.environ.get("DRAWSPEC_PANDOC_DIR", "drawspec-svg"))
    try:
        ast = filter_document(json.load(sys.stdin), target, outdir)
    except FenceError as error:
        print(f"drawspec-pandoc: {error}", file=sys.stderr)
        return 1
    json.dump(ast, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
