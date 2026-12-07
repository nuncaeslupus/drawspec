#!/usr/bin/env python3
"""Regenerate `src/drawspec/fonts/emoji.ttf`, the emoji fallback for PNG export.

The PNG rasteriser reads only drawspec's bundled fonts, so an emoji needs one of
its own. Noto Emoji (monochrome, OFL) is used at weight 400; the colour Noto is
about ten times larger. The source is the @fontsource/noto-emoji npm package,
which ships the font in unicode-range pieces:

    curl -sL https://registry.npmjs.org/@fontsource/noto-emoji/-/noto-emoji-5.3.3.tgz | tar xz
    uv run python tools/emoji_font.py package/files

Three changes from upstream:
- the pieces are merged into one file;
- every code point below U+00A9 (space, digits, ASCII) is dropped, so the
  rasteriser never takes plain text after an emoji from this font;
- the em is set to the glyphs' advance (2600 units), so one emoji is one em
  wide, as `fontlib` measures it.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from fontTools import subset
from fontTools.merge import Merger
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parent.parent / "src" / "drawspec" / "fonts" / "emoji.ttf"
FIRST_KEPT = 0xA9  # (c), the first emoji code point; everything below is text


def build(pieces: Path, out: Path = OUT) -> None:
    files = sorted(pieces.glob("noto-emoji-*-400-normal.woff"))
    if not files:
        sys.exit(f"no noto-emoji-*-400-normal.woff in {pieces}")
    with tempfile.TemporaryDirectory() as scratch:
        plain = []
        for file in files:
            font = TTFont(file)
            font.flavor = None
            for tag in ("STAT", "vhea", "vmtx"):  # not mergeable, and unused
                if tag in font:
                    del font[tag]
            path = Path(scratch) / f"{file.stem}.ttf"
            font.save(path)
            plain.append(str(path))
        merged = Merger().merge(plain)
    options = subset.Options()
    options.layout_features = ["*"]  # keep ZWJ sequences and skin tones
    options.name_IDs = ["*"]
    options.notdef_outline = True
    options.glyph_names = True
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=[u for u in merged.getBestCmap() if u >= FIRST_KEPT])
    subsetter.subset(merged)
    advance = merged["hmtx"][merged.getBestCmap()[0x1F600]][0]
    merged["head"].unitsPerEm = advance
    merged.save(out)
    print(f"wrote {out} ({out.stat().st_size:,} bytes, {len(merged.getBestCmap())} code points)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pieces", type=Path, help="the package's files/ directory")
    build(parser.parse_args().pieces)


if __name__ == "__main__":
    main()
