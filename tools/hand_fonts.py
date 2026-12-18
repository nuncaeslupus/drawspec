#!/usr/bin/env python3
"""Regenerate the sketch look's handwritten fonts in `src/drawspec/fonts/hand/`.

Two families, both drawn by hand and both free to bundle:

- **Shantell Sans** (SIL OFL 1.1), regular and bold, from the @fontsource npm
  package's Latin pieces. Its bouncy contextual alternates and ligatures are
  dropped (GSUB removed, `kern` kept), because drawspec measures advances and
  kerning only: a glyph swapped at render time would no longer fit its box.
- **Comic Mono** (MIT), regular and bold, a handwritten monospace, so code and
  entity columns still line up. Used as published.

    npm=https://registry.npmjs.org
    curl -sL $npm/@fontsource/shantell-sans/-/shantell-sans-5.3.1.tgz | tar xz -C shantell
    curl -sL $npm/comic-mono/-/comic-mono-0.0.1.tgz | tar xz -C comic
    uv run python tools/hand_fonts.py shantell/package comic/package
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parents[1] / "src" / "drawspec" / "fonts" / "hand"


def shantell(source: Path, weight: int, target: Path) -> None:
    font = TTFont(source / "files" / f"shantell-sans-latin-{weight}-normal.woff")
    font.flavor = None
    options = subset.Options()
    options.layout_features = ["kern"]
    options.name_IDs = ["*"]
    options.notdef_outline = True
    options.drop_tables += ["GSUB", "STAT", "vhea", "vmtx"]
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=font.getBestCmap().keys())
    subsetter.subset(font)
    font.save(target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "shantell", type=Path, help="the unpacked @fontsource/shantell-sans package"
    )
    parser.add_argument("comic", type=Path, help="the unpacked comic-mono package")
    arguments = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    shantell(arguments.shantell, 400, OUT / "shantell.ttf")
    shantell(arguments.shantell, 700, OUT / "shantell-bold.ttf")
    shutil.copyfile(arguments.comic / "ComicMono.ttf", OUT / "comic-mono.ttf")
    shutil.copyfile(arguments.comic / "ComicMono-Bold.ttf", OUT / "comic-mono-bold.ttf")
    for path in sorted(OUT.glob("*.ttf")):
        print(f"{path.name}: {path.stat().st_size // 1024} kB")


if __name__ == "__main__":
    main()
