"""MkDocs plugin: ` ```drawspec ` fences become inline SVG while the site builds.

    plugins:
      - drawspec:
          theme: blueprint     # default theme for every fence (a fence's theme= wins)
          items: false         # data-ds-* item tags on every drawing
          on_error: raise      # raise stops the build; warn draws the message and logs
          interact: false      # copy interact.js and enhance every drawing on load

Readers download SVG, not Python: everything happens in the build. A failing
fence names the page, the fence's line and the pointer. Fences nested in lists or
admonitions need `pymdownx.superfences` with `drawspec.markdown.fence` as a
custom fence (see docs/guide.md).
"""

from __future__ import annotations

import shutil
from pathlib import Path

from mkdocs.config import config_options
from mkdocs.config.base import Config
from mkdocs.config.defaults import MkDocsConfig
from mkdocs.plugins import BasePlugin
from mkdocs.structure.files import Files
from mkdocs.structure.pages import Page

from drawspec.markdown import ON_ERROR, DrawspecExtension

__all__ = ["DrawspecPlugin", "interact_script"]

#: Where the plugin puts its scripts in the built site.
ASSETS = "assets/drawspec"

# Enhances every tagged drawing on the page; interact.js leaves untagged ones alone.
_INIT = """import { enhance } from "./interact.js";
for (const svg of document.querySelectorAll(".drawspec svg")) enhance(svg);
"""


def interact_script() -> Path:
    """`interact.js`: packaged in the wheel, or from the source tree in a checkout."""
    packaged = Path(__file__).parent / "assets" / "interact.js"
    if packaged.is_file():
        return packaged
    return Path(__file__).resolve().parents[2] / "docs" / "playground" / "interact.js"


class _Options(Config):
    theme = config_options.Type(str, default="")
    # Shadows Mapping.items on the class, so the plugin reads it as self.config["items"].
    items = config_options.Type(bool, default=False)  # type: ignore[assignment]
    on_error = config_options.Choice(ON_ERROR, default="raise")
    interact = config_options.Type(bool, default=False)


class DrawspecPlugin(BasePlugin[_Options]):
    """Registers `drawspec.markdown` with the site's defaults."""

    def __init__(self) -> None:
        self.extension: DrawspecExtension | None = None

    def on_config(self, config: MkDocsConfig) -> MkDocsConfig:
        self.extension = DrawspecExtension(
            theme=self.config.theme,
            # interact.js needs the tags to have anything to highlight.
            items=self.config["items"] or self.config.interact,
            on_error=self.config.on_error,
        )
        config.markdown_extensions.append(self.extension)  # type: ignore[arg-type]
        if self.config.interact:
            script = config_options.ExtraScriptValue(f"{ASSETS}/init.js")
            script.type = "module"
            config.extra_javascript.append(script)
        return config

    def on_page_markdown(
        self, markdown: str, /, *, page: Page, config: MkDocsConfig, files: Files
    ) -> str:
        # The Markdown instance for this page is built after this hook, so errors
        # name the page they come from.
        if self.extension is not None:
            self.extension.setConfig("source", page.file.src_uri)
            # MkDocs has cut the front matter; count it back into error lines.
            raw = page.file.content_string
            start = raw.find(markdown.lstrip("\n")[:200]) if markdown.strip() else -1
            self.extension.setConfig("offset", raw.count("\n", 0, start) if start > 0 else 0)
        return markdown

    def on_post_build(self, *, config: MkDocsConfig) -> None:
        if not self.config.interact:
            return
        target = Path(config.site_dir) / ASSETS
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(interact_script(), target / "interact.js")
        (target / "init.js").write_text(_INIT, encoding="utf-8")
