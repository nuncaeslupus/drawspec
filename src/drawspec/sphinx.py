"""Sphinx extension: a `drawspec` directive draws its JSON body.

    # conf.py
    extensions = ["drawspec.sphinx"]
    drawspec_theme = None      # optional site default
    drawspec_items = False     # optional: data-ds-* item tags on every drawing

    .. drawspec::
       :theme: blueprint
       :items:

       {"kind": "flow", ...}

With MyST Markdown the same directive is a ` ```{drawspec} ` fence. HTML builders
get inline SVG in `<div class="drawspec">`, as the Markdown extension writes it;
other builders (LaTeX, man, ...) get the standalone SVG as an image. A body
drawspec refuses stops the build with the file, line and reason.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, ClassVar

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.application import Sphinx
from sphinx.util.docutils import SphinxDirective

from drawspec import __version__
from drawspec.fence import FenceError, draw_fence

__all__ = ["DrawspecDirective", "setup"]


class DrawspecDirective(SphinxDirective):
    """`.. drawspec::` with the document as its body."""

    has_content = True
    option_spec: ClassVar[dict[str, Any]] = {
        "theme": directives.unchanged_required,
        "items": directives.flag,
    }

    def run(self) -> list[nodes.Node]:
        config = self.env.config
        theme = self.options.get("theme") or config.drawspec_theme or None
        items = "items" in self.options or bool(config.drawspec_items)
        where = f"{self.env.doc2path(self.env.docname)}:{self.lineno}"
        source = "\n".join(self.content)
        html = self.env.app.builder.format == "html"
        try:
            svg = draw_fence(
                source,
                theme=theme,
                items=items,
                where=where,
                profile="inline" if html else "standalone",
            )
        except FenceError as error:
            raise self.error(str(error)) from error
        if html:
            return [nodes.raw("", f'<div class="drawspec">{svg}</div>', format="html")]
        # Written beside the doctree cache; the builder copies it like any image.
        folder = Path(self.env.app.doctreedir) / "drawspec"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{hashlib.sha256(svg.encode()).hexdigest()[:16]}.svg"
        path.write_text(svg, encoding="utf-8")
        # Image paths are read relative to the document's own folder.
        here = Path(self.env.doc2path(self.env.docname)).parent
        return [nodes.image(uri=os.path.relpath(path, here))]


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_config_value("drawspec_theme", None, "env")
    app.add_config_value("drawspec_items", False, "env")
    app.add_directive("drawspec", DrawspecDirective)
    return {"version": __version__, "parallel_read_safe": True, "parallel_write_safe": True}
