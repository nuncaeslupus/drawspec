"""Font resolution and metric reading.

Two responsibilities, kept apart from measurement itself:

`FontFile` reads metrics — advance widths, kerning, vertical extents — out of a
font file and nothing else. There is no table of known fonts anywhere in
drawspec: a font it has never seen measures exactly like one it ships, because
both are read the same way. That is what the `text_measurement_error_ratio`
criterion is protecting.

`FontIndex` and `resolve_stack` turn a CSS-style family stack from the theme
(`["Source Sans 3", "DejaVu Sans", "sans-serif"]`) into one font file, falling
back through the stack and finally onto the bundled generic. A fallback is a
substitution, and a substitution is always reported — see
`FontSubstitutionWarning` in `drawspec.errors`.
"""

from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass
from functools import cache, cached_property, lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Final

from fontTools.ttLib import TTFont, TTLibError

#: Font roles drawspec knows. A theme names its stacks with these keys.
FONT_ROLES: Final = ("sans", "serif", "mono")

#: The role of `$...$` maths. Not one of `FONT_ROLES`: no text asks for it, and it has
#: one weight, its bold being characters of its own.
MATH_ROLE: Final = "math"

#: The weights a span can be set in. Bold is a *measured* weight, not a rendering
#: hint: a run drawn bold and measured regular is 3.8 units narrow in one
#: eleven-point word, which puts the next run on top of it.
FONT_WEIGHTS: Final = ("normal", "bold")

#: CSS generic keywords an author or theme may name in a stack, mapped onto the
#: role whose bundled font satisfies them. Naming one of these is a request for
#: the generic, so it terminates a stack without being a failed lookup.
GENERIC_KEYWORDS: Final = {
    "sans-serif": "sans",
    "sans": "sans",
    "serif": "serif",
    "monospace": "mono",
    "mono": "mono",
    "ui-sans-serif": "sans",
    "ui-serif": "serif",
    "ui-monospace": "mono",
}

#: The generic keyword that names each role — used to report a stack with no
#: entries at all, where there is no requested family to name.
GENERIC_KEYWORDS_INVERSE: Final = {
    "sans": "sans-serif",
    "serif": "serif",
    "mono": "monospace",
    "math": "math",
}

_FONTS_DIR: Final = Path(__file__).resolve().parent.parent / "fonts"

#: The handwritten faces the sketch look is set in. Searched first, so a sketch
#: measures the same on every host, whatever it has installed.
HAND_FONTS_DIR: Final = _FONTS_DIR / "hand"

#: Where `FontIndex` looks for host fonts when a theme names a family drawspec
#: does not bundle. Missing directories are skipped, so the same list is safe on
#: every platform.
DEFAULT_SEARCH_PATHS: Final = (
    HAND_FONTS_DIR,
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path("/Library/Fonts"),
    Path("/System/Library/Fonts"),
    Path("C:/Windows/Fonts"),
    Path.home() / ".fonts",
    Path.home() / ".local/share/fonts",
    Path.home() / "Library/Fonts",
)

FONT_SUFFIXES: Final = frozenset({".ttf", ".otf", ".ttc", ".otc"})

# name table ids: 1 = family, 2 = subfamily, 16 = typographic family.
_NAME_FAMILY: Final = 1
_NAME_SUBFAMILY: Final = 2
_NAME_TYPOGRAPHIC_FAMILY: Final = 16

#: Subfamily names that mark the upright, normal-weight face — the one a family
#: name without further qualification means.
_REGULAR_SUBFAMILIES: Final = frozenset({"regular", "book", "roman", "normal", ""})

#: Subfamily names that mark the upright bold face. Italics are excluded: a
#: bold-italic face is not what `**bold**` asks for.
_BOLD_SUBFAMILIES: Final = frozenset({"bold", "semibold", "demibold", "heavy", "black"})


def bundled_font_path(role: str, weight: str = "normal") -> Path:
    """The bundled generic font file for `role` at `weight`.

    Raises:
        KeyError: `role` or `weight` is not one drawspec knows.
    """
    if role == MATH_ROLE:
        return _FONTS_DIR / "math.ttf"
    if role not in FONT_ROLES:
        raise KeyError(f"unknown font role {role!r}; expected one of {', '.join(FONT_ROLES)}")
    if weight not in FONT_WEIGHTS:
        raise KeyError(f"unknown weight {weight!r}; expected one of {', '.join(FONT_WEIGHTS)}")
    stem = role if weight == "normal" else f"{role}-{weight}"
    return _FONTS_DIR / f"{stem}.ttf"


@cache
def bundled_emoji_path() -> Path:
    """The bundled emoji font (Noto Emoji, monochrome), a fallback for a PNG's emoji.

    Never measured with: an emoji is sized at one em whatever font draws it.
    """
    return _FONTS_DIR / "emoji.ttf"


@cache
def _emoji_code_points() -> frozenset[int]:
    """The code points the bundled emoji font draws, each at one em."""
    return frozenset(load_font(bundled_emoji_path())._characters)


def bundled_font_family(role: str) -> str:
    """The family name inside the bundled font for `role`.

    Read from the file rather than hardcoded, so renaming a bundled font cannot
    leave drawspec naming a family it is not actually measuring.
    """
    return load_font(bundled_font_path(role)).family


@dataclass(frozen=True)
class ResolvedFont:
    """The outcome of resolving one family stack."""

    role: str
    """The font role the stack was declared under."""

    family: str
    """The family name of the file actually measured."""

    path: Path
    """The file actually measured."""

    requested: str
    """The first family the stack named — what the author asked for."""

    weight: str = "normal"
    """The weight this file is the face for."""

    substituted: bool = False
    """True when `family` is not what `requested` asked for."""


class FontFile:
    """Metrics for one font file. Immutable in effect; caches what it reads."""

    def __init__(self, path: Path, data: bytes | None = None) -> None:
        self.path = path
        payload = path.read_bytes() if data is None else data
        # A collection (.ttc) is read as its first face; drawspec wants the
        # upright regular, which is face 0 in every collection we have seen.
        self._font = TTFont(io.BytesIO(payload), fontNumber=0, lazy=True)
        self._advances: dict[str, int] = {}
        self._kerning: dict[tuple[str, str], int] = {}
        self._cmap: dict[int, str] | None = None
        self._pair_lookups: list[object] | None = None

    # -- identity ---------------------------------------------------------

    @property
    def family(self) -> str:
        """The family name from the font's own `name` table."""
        return read_family_name(self._font) or self.path.stem

    @cached_property
    def units_per_em(self) -> int:
        return int(self._font["head"].unitsPerEm)

    # -- vertical metrics -------------------------------------------------

    @cached_property
    def ascent(self) -> float:
        """Height above the baseline, in font units.

        `hhea` is the line-layout metric browsers and SVG renderers use, so it
        is what a box sized by drawspec must reserve. `OS/2` typographic values
        are the documented fallback for a font with an empty `hhea`.
        """
        ascent = float(self._font["hhea"].ascent)
        if ascent:
            return ascent
        if "OS/2" in self._font:
            return float(self._font["OS/2"].sTypoAscender)
        return float(self._font["head"].yMax)

    @cached_property
    def descent(self) -> float:
        """Depth below the baseline, in font units, as a positive magnitude."""
        descent = float(self._font["hhea"].descent)
        if descent:
            return abs(descent)
        if "OS/2" in self._font:
            return abs(float(self._font["OS/2"].sTypoDescender))
        return abs(float(self._font["head"].yMin))

    # -- horizontal metrics -----------------------------------------------

    @property
    def _characters(self) -> dict[int, str]:
        if self._cmap is None:
            self._cmap = dict(self._font.getBestCmap())
        return self._cmap

    def glyph_name(self, character: str) -> str | None:
        """The glyph the font maps `character` to, or None if it maps none."""
        return self._characters.get(ord(character))

    def _measured_glyph(self, character: str) -> str | None:
        """The glyph measured for `character`: none for a pictograph from U+1F000 up.

        Viewers draw emoji from their own emoji font, at about one em, so a text font's
        own glyph (system DejaVu Sans has some; the bundled subset has none) must not
        size the box, or the drawing changes with the fonts installed.
        """
        if "\U0001f000" <= character <= "\U0001faff":
            return None
        return self.glyph_name(character)

    @property
    def notdef_advance(self) -> int:
        """The advance used for a character the font does not cover.

        Glyph 0 is `.notdef` by definition, so an uncovered character measures
        as the width the font itself would draw for it — never as zero, which
        would silently under-size a box.
        """
        return self.glyph_advance(self._font.getGlyphOrder()[0])

    def glyph_advance(self, glyph: str) -> int:
        """Advance width of `glyph` in font units."""
        advance = self._advances.get(glyph)
        if advance is None:
            advance = int(self._font["hmtx"].metrics[glyph][0])
            self._advances[glyph] = advance
        return advance

    def advance(self, character: str) -> int:
        """Advance width of `character` in font units; a fallback width if uncovered."""
        glyph = self._measured_glyph(character)
        return self._uncovered_advance(character) if glyph is None else self.glyph_advance(glyph)

    def _uncovered_advance(self, character: str) -> int:
        """What a character this font lacks is measured at.

        A browser draws CJK and emoji from a fallback font at about one em, so
        measuring them at `.notdef` (0.6 em here) sizes the box too small for the
        text. East Asian Wide and Fullwidth characters are measured at one em, as
        `textgrid` already counts them as two cells; anything else keeps `.notdef`.
        Pictographs from U+1F000 up count as wide by code point too, and so does
        any character the bundled emoji font draws (a PNG takes it from there).
        """
        if (
            "\U0001f000" <= character <= "\U0001faff"
            or ord(character) in _emoji_code_points()
            or unicodedata.east_asian_width(character) in ("W", "F")
        ):
            return self.units_per_em
        return self.notdef_advance

    def _fallback_advance(self, character: str, fallbacks: tuple[Path, ...]) -> float:
        advance = self._uncovered_advance(character)
        if advance == self.units_per_em:  # an emoji, or an East Asian character
            return advance
        for path in fallbacks:
            font = load_font(path)
            glyph = font.glyph_name(character)
            if glyph is not None:
                return font.glyph_advance(glyph) * self.units_per_em / font.units_per_em
        return advance

    # -- kerning ----------------------------------------------------------

    @property
    def _pair_positioning(self) -> list[object]:
        """Every GPOS `PairPos` subtable reachable from the `kern` feature.

        Collected once, in feature order. Queried per pair rather than expanded
        into a pair table, because `ClassDef2`'s class 0 covers every glyph not
        otherwise listed — expanding it would mean materialising the whole
        cross-product of the font.
        """
        if self._pair_lookups is not None:
            return self._pair_lookups

        subtables: list[object] = []
        if "GPOS" in self._font:
            gpos = self._font["GPOS"].table
            indices: set[int] = set()
            for record in gpos.FeatureList.FeatureRecord:
                if record.FeatureTag == "kern":
                    indices.update(record.Feature.LookupListIndex)
            for index in sorted(indices):
                for subtable in gpos.LookupList.Lookup[index].SubTable:
                    if subtable.__class__.__name__ == "ExtensionPos":
                        subtable = subtable.ExtSubTable
                    if subtable.__class__.__name__ == "PairPos":
                        subtables.append(subtable)
        self._pair_lookups = subtables
        return subtables

    @staticmethod
    def _x_advance(value: object) -> int:
        return int(getattr(value, "XAdvance", 0) or 0) if value is not None else 0

    def _gpos_kerning(self, left: str, right: str) -> int | None:
        for subtable in self._pair_positioning:
            coverage = subtable.Coverage.glyphs  # type: ignore[attr-defined]
            if left not in coverage:
                continue
            if subtable.Format == 1:  # type: ignore[attr-defined]
                pair_set = subtable.PairSet[coverage.index(left)]  # type: ignore[attr-defined]
                for record in pair_set.PairValueRecord:
                    if record.SecondGlyph == right:
                        return self._x_advance(record.Value1)
            elif subtable.Format == 2:  # type: ignore[attr-defined]
                first = subtable.ClassDef1.classDefs.get(left, 0)  # type: ignore[attr-defined]
                second = subtable.ClassDef2.classDefs.get(right, 0)  # type: ignore[attr-defined]
                records = subtable.Class1Record  # type: ignore[attr-defined]
                if first >= len(records):
                    continue
                class2 = records[first].Class2Record
                if second >= len(class2):
                    continue
                return self._x_advance(class2[second].Value1)
        return None

    def _legacy_kerning(self, left: str, right: str) -> int:
        if "kern" not in self._font:
            return 0
        for table in self._font["kern"].kernTables:
            value = table.kernTable.get((left, right))
            if value:
                return int(value)
        return 0

    def kerning(self, left: str, right: str) -> int:
        """Kern adjustment between two glyphs, in font units (usually negative).

        GPOS wins over the legacy `kern` table when a font carries both, because
        GPOS is what an OpenType renderer applies. Within GPOS the first
        subtable that covers the pair wins — the shaping rule for a single kern
        feature, and the only case a diagram label reaches.
        """
        cached = self._kerning.get((left, right))
        if cached is not None:
            return cached
        value = self._gpos_kerning(left, right)
        if value is None:
            value = self._legacy_kerning(left, right)
        self._kerning[(left, right)] = value
        return value

    # -- text -------------------------------------------------------------

    def text_advance(self, text: str, fallbacks: tuple[Path, ...] = ()) -> float:
        """Advance width of `text` in font units, kerning included.

        A character this font lacks is measured in the first of `fallbacks` that has
        it, which is where a renderer finds it too.
        """
        if not text:
            return 0.0
        glyphs = [self._measured_glyph(character) for character in text]
        total = float(
            sum(
                self._fallback_advance(character, fallbacks)
                if glyph is None
                else self.glyph_advance(glyph)
                for character, glyph in zip(text, glyphs, strict=True)
            )
        )
        for left, right in pairwise(glyphs):
            if left is not None and right is not None:
                total += self.kerning(left, right)
        return total


@lru_cache(maxsize=64)
def load_font(path: Path) -> FontFile:
    """Load and cache the metrics for the font at `path`."""
    return FontFile(path)


def read_family_name(font: TTFont) -> str | None:
    """The family name a stack would have to name to select `font`.

    Prefers the typographic family (name id 16) when the font declares one, so a
    face like "Foo Display Semibold" is found under "Foo Display".
    """
    for name_id in (_NAME_TYPOGRAPHIC_FAMILY, _NAME_FAMILY):
        record = font["name"].getDebugName(name_id)
        if record:
            return str(record)
    return None


def _read_subfamily(font: TTFont) -> str:
    return str(font["name"].getDebugName(_NAME_SUBFAMILY) or "")


class FontIndex:
    """Family name to font file, built by reading the fonts under a search path.

    Built lazily and once: a host with a few hundred fonts costs one scan per
    process, and a process that only ever uses bundled fonts pays nothing.
    """

    def __init__(self, search_paths: tuple[Path, ...]) -> None:
        self._search_paths = search_paths
        self._index: dict[tuple[str, str], Path] | None = None

    @property
    def families(self) -> dict[tuple[str, str], Path]:
        if self._index is None:
            self._index = self._build()
        return self._index

    def _build(self) -> dict[tuple[str, str], Path]:
        index: dict[tuple[str, str], Path] = {}
        for directory in self._search_paths:
            if not directory.is_dir():
                continue
            for path in sorted(directory.rglob("*")):
                if path.suffix.lower() not in FONT_SUFFIXES or not path.is_file():
                    continue
                self._add(path, index)
        return index

    @staticmethod
    def _add(path: Path, index: dict[tuple[str, str], Path]) -> None:
        try:
            font = TTFont(path, fontNumber=0, lazy=True)
            family = read_family_name(font)
            subfamily = _read_subfamily(font).strip().lower()
            font.close()
        except (TTLibError, OSError, KeyError, UnicodeDecodeError):
            # An unreadable font file is not drawspec's problem to report: it is
            # simply not a candidate. Every other family still resolves.
            return
        if not family:
            return
        # Only the upright faces are indexed. An italic is not what any span in
        # drawspec's vocabulary asks for, and a bold-italic is not `**bold**`.
        if subfamily in _REGULAR_SUBFAMILIES:
            weight = "normal"
        elif subfamily in _BOLD_SUBFAMILIES:
            weight = "bold"
        else:
            return
        index.setdefault((family.strip().lower(), weight), path)

    def lookup(self, family: str, weight: str = "normal") -> Path | None:
        return self.families.get((family.strip().lower(), weight))


@lru_cache(maxsize=8)
def _index_for(search_paths: tuple[Path, ...]) -> FontIndex:
    return FontIndex(search_paths)


def default_search_paths() -> tuple[Path, ...]:
    """The host font directories to scan, in order.

    Every platform's directories are listed together rather than switched on
    `sys.platform`, because a directory that does not exist is skipped anyway and
    one list is one thing to reason about.
    """
    return DEFAULT_SEARCH_PATHS


def resolve_stack(
    role: str, stack: tuple[str, ...], search_paths: tuple[Path, ...], weight: str = "normal"
) -> ResolvedFont:
    """Resolve one family stack to a single font file.

    Each entry is tried in order and may be a family name, a CSS generic keyword
    (`sans-serif`, `serif`, `monospace`), or the path of a font file. The bundled
    generic for `role` is the last resort, so resolution never fails — but
    anything other than the first entry is recorded as a substitution.

    Raises:
        KeyError: `role` is not one of `FONT_ROLES`.
    """
    bundled = bundled_font_path(role, weight)  # validates both before anything else
    index = _index_for(search_paths)
    requested = stack[0] if stack else GENERIC_KEYWORDS_INVERSE[role]

    for position, entry in enumerate(stack):
        if role == MATH_ROLE and _same_family(entry, load_font(bundled).family):
            path: Path | None = bundled  # whatever cut of it the host has
        else:
            path = _resolve_entry(entry, index, weight)
        if path is None:
            continue
        family = load_font(path).family
        return ResolvedFont(
            role=role,
            family=family,
            path=path,
            requested=requested,
            weight=weight,
            # Falling through the stack is only a *substitution* if the metrics
            # changed. Asking for "DejaVu Sans" and getting the bundled copy of
            # DejaVu Sans is the font that was asked for, whichever entry
            # supplied it — warning about it would be noise, and noise is how a
            # warning that matters gets ignored.
            substituted=position > 0 and not _same_family(family, requested),
        )

    bundled_family = load_font(bundled).family
    return ResolvedFont(
        role=role,
        family=bundled_family,
        path=bundled,
        requested=requested,
        weight=weight,
        substituted=not _same_family(bundled_family, requested),
    )


def fallback_paths(
    role: str, stack: tuple[str, ...], search_paths: tuple[Path, ...], weight: str = "normal"
) -> tuple[Path, ...]:
    """Where a character the resolved font lacks is looked for, in order.

    The rest of the stack, as a browser does, then the bundled faces: the role's own,
    the sans, and the maths face, which has the signs DejaVu's subsets do not.
    """
    index = _index_for(search_paths)
    named = [_resolve_entry(entry, index, weight) for entry in stack]
    bundled = [bundled_font_path(each, weight) for each in (role, "sans", MATH_ROLE)]
    return tuple(dict.fromkeys(path for path in (*named, *bundled) if path is not None))


def _same_family(resolved: str, requested: str) -> bool:
    """Whether the resolved font is the family that was asked for."""
    return resolved.strip().lower() == requested.strip().lower()


def _resolve_entry(entry: str, index: FontIndex, weight: str = "normal") -> Path | None:
    """One stack entry to a font file: generic keyword, file path, or family.

    A family with no face at this weight is *not* a match — falling through to
    the next entry, and finally to the bundled bold, is better than measuring a
    bold span against a regular face.
    """
    keyword = GENERIC_KEYWORDS.get(entry.strip().lower())
    if keyword is not None:
        return bundled_font_path(keyword, weight)

    candidate = Path(entry).expanduser()
    if candidate.suffix.lower() in FONT_SUFFIXES and candidate.is_file():
        return candidate

    return index.lookup(entry, weight)


__all__ = [
    "DEFAULT_SEARCH_PATHS",
    "FONT_ROLES",
    "FONT_WEIGHTS",
    "MATH_ROLE",
    "FontFile",
    "FontIndex",
    "ResolvedFont",
    "bundled_font_family",
    "bundled_font_path",
    "default_search_paths",
    "fallback_paths",
    "load_font",
    "resolve_stack",
]
