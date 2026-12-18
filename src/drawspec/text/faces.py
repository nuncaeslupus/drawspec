"""The hand faces, embedded in a standalone sketched SVG as subset `@font-face` rules.

A standalone SVG (a linked `.svg`, an `<img>`) cannot rely on its reader having
Shantell Sans or Comic Mono, and text measured in one face but shown in another
overflows. So `--profile standalone` carries the faces it uses, cut down to the
glyphs it uses (a few kB each, as a data URI). Inline SVG never does: the page
loads the face (the docs, the plugins, the playground), and the embedding-safety
check allows exactly these rules, in `standalone` only.

Only the bundled hand faces are ever embedded, so nothing a theme names can
smuggle another font file into a drawing.
"""

from __future__ import annotations

import base64
import io
import re
from collections.abc import Iterable, Mapping
from typing import Final

from fontTools import subset
from fontTools.ttLib import TTFont

from drawspec.text.fontlib import HAND_FONTS_DIR

#: Each embeddable face: (family, weight) to its file in `fonts/hand/`.
HAND_FACES: Final[Mapping[tuple[str, str], str]] = {
    ("Shantell Sans", "normal"): "shantell.ttf",
    ("Shantell Sans", "bold"): "shantell-bold.ttf",
    ("Comic Mono", "normal"): "comic-mono.ttf",
    ("Comic Mono", "bold"): "comic-mono-bold.ttf",
}

_WEIGHTS: Final = {"normal": "400", "bold": "700"}

#: One rule as `font_faces` writes it: the only `<style>` content a standalone
#: drawing may carry besides a multi-theme render's colours.
FACE_RULE: Final = re.compile(
    r"@font-face\{font-family:'(?:Shantell Sans|Comic Mono)';font-weight:(?:400|700);"
    r"src:url\(data:font/ttf;base64,[A-Za-z0-9+/]+=*\) format\('truetype'\)\}"
)

#: The whole element, as `font_faces` writes it.
FACE_STYLE: Final = re.compile(rf"<style>(?:{FACE_RULE.pattern})+</style>")


def _subset(path: str, text: str) -> bytes:
    font = TTFont(HAND_FONTS_DIR / path, recalcTimestamp=False)
    options = subset.Options()
    options.layout_features = ["kern"]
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
    """A `<style>` of `@font-face` rules for the hand faces in `used`, or "".

    `used` maps (family, weight) to the characters set in it; faces that are not
    bundled hand faces are skipped. Deterministic: the same text gives the same
    bytes, so a committed SVG does not churn.
    """
    rules = []
    for (family, weight), characters in sorted(used.items()):
        name = HAND_FACES.get((family, weight))
        text = "".join(sorted(set("".join(characters))))
        if name is None or not text.strip():
            continue
        data = base64.b64encode(_subset(name, text)).decode("ascii")
        rules.append(
            f"@font-face{{font-family:'{family}';font-weight:{_WEIGHTS[weight]};"
            f"src:url(data:font/ttf;base64,{data}) format('truetype')}}"
        )
    return f"<style>{''.join(rules)}</style>" if rules else ""


__all__ = ["FACE_RULE", "FACE_STYLE", "HAND_FACES", "font_faces"]
