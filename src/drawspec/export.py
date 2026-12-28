"""Raster export: the same drawing as a PNG, for the places an SVG cannot go.

An SVG is the product — it scales, it inherits the page's ink, and it diffs. But
a chat message, a slide, an issue tracker's attachment field or a word processor
wants a picture file, and asking every user to find a converter that sets the
text in some other font is how a label that fitted comes out clipped.

So this module is deliberately small, and makes three decisions on the user's
behalf:

**It rasterises the `standalone` profile.** The inline profile draws in
`currentColor`, which means "the ink of the page around me" — and a PNG has no
page around it. Standalone resolves that ink to the theme's explicit value, which
is exactly what a converter needs.

**The background is a choice of three, not a colour.** `light` is the theme's ink
on white; `dark` swaps the ink for a light one on near-black, which is what the
inline SVG does by itself on a dark page; `transparent` is the theme's ink on
nothing. Every colour a brand theme declares was already checked to read at 3:1
on both a white and a `#121212` page (see `drawspec.brand`), so those are the two
pages offered.

**It is set in the fonts the layout was measured with.** The renderer is told to
ignore the host's fonts and is handed the very files `TextMeasurer` resolved —
the bundled DejaVu faces unless the theme names a family the host has. A
renderer that chose its own fallback would draw text a few units wider than the
box it was measured into, and the PNG would have the overflow the SVG was
refused for. With only the bundled fonts in play the output is byte-identical
on every machine.

The renderer is `resvg-py`: one self-contained wheel (resvg compiled in, no
Cairo, no system libraries), and the optional extra `drawspec[png]`. It encodes
PNG only, which is why there is no WebP here — see `docs/proposals/exports.md`.
"""

from __future__ import annotations

import html
import re
import unicodedata
import warnings
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Final

from drawspec.emit import _font_family
from drawspec.errors import ExportError
from drawspec.render import render_document, sketched
from drawspec.schema import Document, parse_document
from drawspec.text.fontlib import (
    FONT_ROLES,
    FONT_WEIGHTS,
    MATH_ROLE,
    bundled_emoji_path,
    bundled_font_family,
    bundled_font_path,
    load_font,
)
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme, load_theme

#: The raster formats `render --format` accepts beside `svg` and `text`.
IMAGE_FORMATS: Final = ("png",)

#: The pages a PNG can be drawn on. `light` first: it is the default.
BACKGROUNDS: Final = ("light", "dark", "transparent")

#: Pixels per SVG user unit. Two, because a PNG is most often looked at on a
#: high-density screen, where one pixel per unit is visibly soft; a document 640
#: wide comes out about 1330 pixels across.
DEFAULT_SCALE: Final = 2.0

#: The largest scale accepted. Eight already makes a 640-wide drawing over five
#: thousand pixels across; past it a typo (`--scale 20`) would allocate
#: gigabytes before anyone noticed.
MAX_SCALE: Final = 8.0

#: The most pixels a PNG may have, width times height after `scale`. A starting value:
#: 16 million is 4000 x 4000, which rasterises in a few seconds and a few hundred
#: megabytes; the document's own `width` is otherwise unbounded, so without this a
#: large one allocates what `MAX_SCALE` exists to prevent.
MAX_PIXELS: Final = 16_000_000

#: The two pages. The dark one is `drawspec.brand.DARK_PAGE`, the page every
#: derived colour is checked against, so a brand accent reads on it.
LIGHT_PAGE: Final = "#ffffff"
DARK_PAGE: Final = "#121212"

#: The ink on the dark page: what the inline SVG would inherit from a dark
#: stylesheet. Not pure white, which glares against near-black at small sizes.
DARK_INK: Final = "#e8e8e8"

#: What a user without the extra is told, in full.
MISSING_EXTRA: Final = (
    "PNG export needs drawspec's optional renderer, which is not installed: "
    "pip install 'drawspec[png]'"
)


def render_png(
    document: Document | Mapping[str, Any],
    theme: Theme | str | Path | None = None,
    *,
    scale: float = DEFAULT_SCALE,
    background: str = "light",
) -> bytes:
    """Render a document to PNG bytes.

    Args:
        document: a parsed `Document`, or a mapping as read from JSON.
        theme: as for `render`; the document's own `theme` is used when None.
        scale: pixels per SVG unit, above 0 and at most `MAX_SCALE`.
        background: one of `BACKGROUNDS`.

    Raises:
        ExportError: the `png` extra is not installed.
        ValueError: `scale` or `background` is out of range.
        DrawspecError: anything `render` refuses, refused the same way.
    """
    if background not in BACKGROUNDS:
        raise ValueError(
            f"unknown background {background!r}; expected one of {', '.join(BACKGROUNDS)}"
        )
    if not 0 < scale <= MAX_SCALE:
        raise ValueError(f"scale must be above 0 and at most {MAX_SCALE:g}, got {scale:g}")
    parsed = document if isinstance(document, Document) else parse_document(document)
    resolved = load_theme(theme if theme is not None else (parsed.theme or None))
    if background == "dark":
        resolved = replace(resolved, canvas=replace(resolved.canvas, ink=DARK_INK))
    svg = render_document(parsed, resolved, "standalone")
    # A sketch is set in the hand faces, which the rasteriser must be handed too.
    resolved = sketched(resolved, parsed)

    box = re.search(r'viewBox="[^"]*?([\d.]+) ([\d.]+)"', svg)
    if box:
        wide, high = float(box.group(1)) * scale, float(box.group(2)) * scale
        if wide * high > MAX_PIXELS:
            raise ExportError(
                f"the PNG would be {wide:.0f} x {high:.0f} pixels; at most {MAX_PIXELS:,} "
                f"pixels are allowed (about {MAX_PIXELS**0.5:.0f} x {MAX_PIXELS**0.5:.0f}). "
                "Lower `scale` or the document's `width` and `height`."
            )

    _refuse_uncovered_text(svg, font_files(resolved))

    svg = _placed(svg, resolved)
    rasterise = _renderer()
    page = {"light": LIGHT_PAGE, "dark": DARK_PAGE, "transparent": None}[background]
    return rasterise(
        svg_string=svg,
        background=page,
        zoom=scale,
        skip_system_fonts=True,
        font_files=[str(path) for path in font_files(resolved)],
        font_family=bundled_font_family("sans"),
        sans_serif_family=bundled_font_family("sans"),
        serif_family=bundled_font_family("serif"),
        monospace_family=bundled_font_family("mono"),
    )


_TEXT_ELEMENT: Final = re.compile(r"<text\b([^>]*)>(.*?)</text>", re.DOTALL)
_RUN: Final = re.compile(r"<tspan\b([^>]*)>([^<]*)</tspan>|([^<]+)", re.DOTALL)
_ATTRIBUTE: Final = re.compile(r'([\w-]+)="([^"]*)"')


def _placed(svg: str, theme: Theme) -> str:
    """`svg` with every line that needs two faces set piece by piece, each at its own x.

    The rasteriser shapes a line as a whole: when the line's face lacks one character
    and another face has them all, it sets the *whole* line in that other face. The
    maths face has the Latin letters too, so one `$x$` would turn its sentence into
    serifs. A piece with an `x` is a line of its own to it, and drawspec knows where
    each piece goes, having measured them. Lines in one face are left as they are.
    """
    measurer = TextMeasurer(theme.font.stacks())
    roles = {_font_family(stack): role for role, stack in theme.font.stacks().items()}
    emoji = load_font(bundled_emoji_path())

    def fonts(family: str, weight: str) -> tuple[Path, ...]:
        role = roles[family]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return (measurer.resolve(role, weight).path, *measurer.fallback(role, weight))

    def face(cluster: str, paths: tuple[Path, ...]) -> Path:
        if all(emoji.glyph_name(c) for c in cluster if not c.isascii()) and not cluster.isascii():
            return paths[0]
        covering = (p for p in paths if all(load_font(p).glyph_name(c) for c in cluster))
        return next(covering, paths[0])

    def place(match: re.Match[str]) -> str:
        outer: dict[str, str] = dict(_ATTRIBUTE.findall(match.group(1)))
        size = float(outer["font-size"])
        runs: list[tuple[dict[str, str], str, float]] = []
        mixed = False
        for attributes, spanned, bare in _RUN.findall(match.group(2)):
            own: dict[str, str] = dict(_ATTRIBUTE.findall(attributes))
            family = html.unescape(own.get("font-family") or outer["font-family"])
            weight = own.get("font-weight") or outer.get("font-weight") or "normal"
            if family not in roles:
                return match.group(0)
            paths = fonts(family, weight)
            mixed = mixed or roles[family] == MATH_ROLE
            pieces: list[tuple[Path, str]] = []
            for cluster in _clusters(html.unescape(spanned or bare)):
                path = face(cluster, paths)
                if pieces and (pieces[-1][0] == path or cluster == " "):
                    pieces[-1] = (pieces[-1][0], pieces[-1][1] + cluster)
                else:
                    pieces.append((path, cluster))
            for path, text in pieces:
                font = load_font(path)
                named = dict(own)
                if path != paths[0]:
                    named["font-family"] = f"'{font.family}'"
                    mixed = True
                scale = float(own.get("font-size", size)) / font.units_per_em
                runs.append((named, text, font.text_advance(text) * scale))
                own.pop("dy", None)  # moves the first piece, and all after it
        if not mixed:
            return match.group(0)
        total = sum(width for _, _, width in runs)
        x = float(outer["x"]) - total * {"middle": 0.5, "end": 1.0}.get(
            outer.pop("text-anchor", "start"), 0.0
        )
        y = float(outer["y"])
        written = []
        for own, text, width in runs:
            y += float(own.pop("dy", 0))
            own = {"x": f"{x:.3f}", "y": f"{y:.3f}", **own}
            written.append(f"<tspan{_markup(own)}>{html.escape(text)}</tspan>")
            x += width
        return f"<text{_markup(outer)}>{''.join(written)}</text>"

    return _TEXT_ELEMENT.sub(place, svg)


def _markup(attributes: Mapping[str, str]) -> str:
    """Attributes as they were read, so already escaped."""
    return "".join(f' {name}="{value}"' for name, value in attributes.items())


def _clusters(text: str) -> list[str]:
    """`text` in characters, a combining mark kept with the letter it sits on."""
    found: list[str] = []
    for character in text:
        if found and unicodedata.combining(character):
            found[-1] += character
        else:
            found.append(character)
    return found


def _refuse_uncovered_text(svg: str, files: tuple[Path, ...]) -> None:
    """Refuse a PNG whose text has characters none of its fonts can draw.

    The rasteriser ignores system fonts (that is what keeps the output identical
    everywhere), so a character outside the bundled fonts, such as CJK, would be
    dropped without a sign (emoji are covered: a monochrome emoji font is bundled).
    A browser draws it from a fallback font, so the SVG is fine; for a PNG, say
    which characters and what to do.
    """
    fonts = [load_font(path) for path in files]
    # Only drawn text: <text> (with its <tspan>s), not <title> or <desc> metadata.
    drawn = re.findall(r"<text\b[^>]*>(.*?)</text>", svg, flags=re.DOTALL)
    text = html.unescape("".join(re.sub(r"<[^>]*>", "", chunk) for chunk in drawn))
    missing = sorted(
        {
            c
            for c in text
            if not c.isspace()
            and c.isprintable()
            and all(font.glyph_name(c) is None for font in fonts)
        }
    )
    if missing:
        shown = " ".join(missing[:12]) + (" ..." if len(missing) > 12 else "")
        raise ExportError(
            f"the PNG fonts have no glyph for: {shown}. A PNG is drawn only from the bundled "
            "fonts and would silently omit them; render the SVG instead (a browser falls back "
            "to a font that has them), or use a theme whose font covers these characters."
        )


def font_files(theme: Theme) -> tuple[Path, ...]:
    """Every font file the layout of a drawing in `theme` was measured against.

    The bundled faces always, because a generic keyword at the end of a stack
    names them; and whichever file each role and weight resolved to, which is
    the same file unless the theme names a family the host has installed.
    Substitution is not re-reported here: rendering the SVG already did.
    """
    measurer = TextMeasurer(theme.font.stacks())
    found: list[Path] = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for role in FONT_ROLES:
            for weight in FONT_WEIGHTS:
                for path in (bundled_font_path(role, weight), measurer.resolve(role, weight).path):
                    if path not in found:
                        found.append(path)
        for path in (measurer.resolve(MATH_ROLE).path, bundled_font_path(MATH_ROLE)):
            if path not in found:
                found.append(path)
    found.append(bundled_emoji_path())
    return tuple(found)


def _renderer() -> Callable[..., bytes]:
    """`resvg_py.svg_to_bytes`, or the install line when the extra is missing."""
    try:
        from resvg_py import svg_to_bytes
    except ImportError:
        raise ExportError(MISSING_EXTRA) from None
    return svg_to_bytes


def available() -> bool:
    """Whether PNG export can run here — the `png` extra is installed."""
    try:
        _renderer()
    except ExportError:
        return False
    return True


__all__ = [
    "BACKGROUNDS",
    "DEFAULT_SCALE",
    "IMAGE_FORMATS",
    "MAX_SCALE",
    "available",
    "font_files",
    "render_png",
]
