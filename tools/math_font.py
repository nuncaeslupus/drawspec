#!/usr/bin/env python3
"""Regenerate `src/drawspec/fonts/math.ttf`, the face of `$...$` maths in labels.

STIX Two Math (SIL OFL 1.1) from the @fontsource npm package, cut from 390 kB of
WOFF2 to what `drawspec.text.maths` can write, and to the signs the DejaVu
subsets lack: no layout tables but `kern` and `mark`, since drawspec draws a line
of maths and never lays out a formula.

    npm=https://registry.npmjs.org
    curl -sL $npm/@fontsource/stix-two-math/-/stix-two-math-6.0.0.tgz | tar xz
    uv run --with brotli python tools/math_font.py package
"""

from __future__ import annotations

import argparse
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parents[1] / "src" / "drawspec" / "fonts" / "math.ttf"
SOURCE = "stix-two-math-math-400-normal.woff2"

#: (first, last) code points kept.
KEPT = (
    (0x20, 0x7E),  # ASCII: upright words, digits, brackets
    (0xA0, 0x17F),  # Latin letters with accents
    (0x300, 0x30C),  # Combining accents: a hat, a bar, a tilde, dots
    (0x391, 0x3F6),  # Greek
    (0x2000, 0x2057),  # Spaces, dashes, primes
    (0x2070, 0x209C),  # Superscripts and subscripts
    (0x20D7, 0x20D7),  # A vector's arrow
    (0x2100, 0x214F),  # Letterlike: R, N, Z, l, h-bar
    (0x2190, 0x21FF),  # Arrows
    (0x2200, 0x22FF),  # Mathematical operators
    (0x2308, 0x230B),  # Ceilings and floors
    (0x27E8, 0x27E9),  # Angle brackets
    (0x1D400, 0x1D433),  # Bold letters
    (0x1D434, 0x1D49B),  # Italic and bold italic letters
    (0x1D538, 0x1D56B),  # Double-struck letters
    (0x1D6A4, 0x1D755),  # Dotless italics; bold, italic and bold italic Greek
    (0x1D7CE, 0x1D7D7),  # Bold digits
)


def build(package: Path, out: Path = OUT) -> None:
    font = TTFont(package / "files" / SOURCE, recalcTimestamp=False)
    font.flavor = None
    options = subset.Options()
    options.layout_features = ["kern", "mark"]
    options.hinting = False
    options.name_IDs = ["*"]
    options.notdef_outline = True
    options.drop_tables += ["MATH", "GSUB", "STAT", "DSIG", "vhea", "vmtx"]
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=[u for low, high in KEPT for u in range(low, high + 1)])
    subsetter.subset(font)
    font.save(out)
    print(f"wrote {out} ({out.stat().st_size:,} bytes, {len(font.getBestCmap())} code points)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("package", type=Path, help="the unpacked @fontsource/stix-two-math")
    build(parser.parse_args().package)


if __name__ == "__main__":
    main()
