"""The hand and maths faces, embedded in a standalone SVG as subset `@font-face` rules.

A standalone SVG (a linked `.svg`, an `<img>`) cannot rely on its reader having
Shantell Sans, Comic Mono or STIX Two Math, and text measured in one face but shown in another
overflows. So `--profile standalone` carries the faces it uses, cut down to the
glyphs it uses (a few kB each, as a data URI). Inline SVG never does: the page
loads the face (the docs, the plugins, the playground), and the embedding-safety
check allows exactly these rules, in `standalone` only.

Only these bundled faces are ever embedded, so nothing a theme names can
smuggle another font file into a drawing.
"""

from __future__ import annotations

import base64
import io
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Final

from fontTools import subset
from fontTools.ttLib import TTFont

from drawspec.text.fontlib import HAND_FONTS_DIR, bundled_font_path

#: The family of the bundled maths face, in its one weight.
MATH_FAMILY: Final = "STIX Two Math"

#: Each embeddable face: (family, weight) to its file.
EMBEDDED_FACES: Final[Mapping[tuple[str, str], Path]] = {
    ("Shantell Sans", "normal"): HAND_FONTS_DIR / "shantell.ttf",
    ("Shantell Sans", "bold"): HAND_FONTS_DIR / "shantell-bold.ttf",
    ("Comic Mono", "normal"): HAND_FONTS_DIR / "comic-mono.ttf",
    ("Comic Mono", "bold"): HAND_FONTS_DIR / "comic-mono-bold.ttf",
    (MATH_FAMILY, "normal"): bundled_font_path("math"),
}

_WEIGHTS: Final = {"normal": "400", "bold": "700"}

#: One rule as `font_faces` writes it: the only `<style>` content a standalone
#: drawing may carry besides a multi-theme render's colours.
FACE_RULE: Final = re.compile(
    r"@font-face\{font-family:'(?:Shantell Sans|Comic Mono|STIX Two Math)';font-weight:(?:400|700);"
    r"src:url\(data:font/ttf;base64,[A-Za-z0-9+/]+=*\) format\('truetype'\)\}"
)

#: The whole element, as `font_faces` writes it.
FACE_STYLE: Final = re.compile(rf"<style>(?:{FACE_RULE.pattern})+</style>")


def _subset(path: Path, text: str) -> bytes:
    font = TTFont(path, recalcTimestamp=False)
    options = subset.Options()
    options.layout_features = ["kern", "mark"]  # `mark` seats a hat or a bar over its letter
    options.hinting = False
    options.drop_tables += ["FFTM"]  # FontForge's timestamps: not subsettable, not needed
    options.notdef_outline = True
    subsetter = subset.Subsetter(options)
    subsetter.populate(text=text + " ")
    subsetter.subset(font)
    buffer = io.BytesIO()
    font.save(buffer)
    return buffer.getvalue()


def font_faces(used: Mapping[tuple[str, str], Iterable[str]]) -> str:
    """A `<style>` of `@font-face` rules for the bundled faces in `used`, or "".

    `used` maps (family, weight) to the characters set in it; faces that are not
    `EMBEDDED_FACES` are skipped. Deterministic: the same text gives the same
    bytes, so a committed SVG does not churn.
    """
    rules = []
    for (family, weight), characters in sorted(used.items()):
        path = EMBEDDED_FACES.get((family, weight))
        text = "".join(sorted(set("".join(characters))))
        if path is None or not text.strip():
            continue
        data = base64.b64encode(_subset(path, text)).decode("ascii")
        rules.append(
            f"@font-face{{font-family:'{family}';font-weight:{_WEIGHTS[weight]};"
            f"src:url(data:font/ttf;base64,{data}) format('truetype')}}"
        )
    return f"<style>{''.join(rules)}</style>" if rules else ""


__all__ = ["EMBEDDED_FACES", "FACE_RULE", "FACE_STYLE", "MATH_FAMILY", "font_faces"]
