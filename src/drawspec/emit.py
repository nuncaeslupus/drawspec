"""SVG emission — the single place styling happens, and therefore the single
place embedding safety is enforced.

Markdown is the sharpest constraint. Pasted inline, a diagram shares a document
with everything else on the page: a global `<style>` leaks into it, an `id`
collides with the diagram above it, and a hardcoded colour survives into dark
mode. The invariants below exist because of that, and they hold for every
rendering family at once because every family converges on `Scene` first.

Two profiles, differing in exactly one thing — what the SVG assumes about its
surroundings:

`inline`
    Pasted into Markdown or HTML. Colour is `currentColor`, so the diagram is
    drawn in the page's own ink and follows it into dark mode. A `viewBox` and
    no explicit dimensions, so it scales to its container.

`standalone`
    A linked `.svg`, or input to a PDF or PNG converter. There is nothing to
    inherit from, so the theme's ink is resolved to an explicit value and the
    root carries `width` and `height`.

Every other invariant is shared: no `<style>` element (one exception, scoped to the
drawing's own root, in a multi-theme render — see `drawspec.variants`), ids namespaced to the
document, no embedded or referenced font (one exception: a standalone drawing set in
the bundled hand faces carries their subset, see `drawspec.text.faces`), and no
colour literal the theme did
not declare. `emit` runs that check on its own output and raises rather than
returning SVG that would fail it.
"""

from __future__ import annotations

import dataclasses
import html
import json
import math
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import blake2b
from typing import Final
from xml.sax.saxutils import escape

from drawspec import sketch
from drawspec.errors import EmitError
from drawspec.links import link_refusal
from drawspec.scene import (
    Ellipse,
    Item,
    Path,
    Polygon,
    Primitive,
    Rect,
    Scene,
    TextLine,
    TextRun,
)
from drawspec.sheet import Palette, Sheet
from drawspec.text.faces import EMBEDDED_FACES, FACE_STYLE, MATH_FAMILY, font_faces
from drawspec.text.fontlib import MATH_ROLE
from drawspec.text.maths import Piece, has_maths, pieces, plain_maths
from drawspec.theme import EdgeRole, NodeRole, SketchConfig, SketchStyle, Theme, load_theme

#: The two embedding profiles, per specification §1.
PROFILES: Final = ("inline", "standalone")

#: Coordinates are rounded to this many decimals before formatting. Three is
#: below a rendered pixel at any plausible scale, and rounding is what makes two
#: runs byte-identical rather than merely equal to within a float wobble.
PRECISION: Final = 3

_ID_PATTERN: Final = re.compile(r'(?<![\w-])id="([^"]*)"')
_URL_PATTERN: Final = re.compile(r"url\(#([^)]*)\)")
_PAINT_PATTERN: Final = re.compile(r'\b(fill|stroke)="([^"]*)"')
_TEXT_CONTENT: Final = re.compile(r"(</?(?:text|tspan|title|desc)\b[^>]*>)[^<]+")
_ITEM_ATTRIBUTE: Final = re.compile(r' data-(?:id|ds-item|ds-from|ds-to)="[^"]*"')
_STYLE_ELEMENT: Final = re.compile(r"<style>(.*?)</style>", re.DOTALL)
_STYLE_ATTRIBUTE: Final = re.compile(r'(?<![\w-])style="([^"]*)"')
_FONT_REFERENCE_PATTERN: Final = re.compile(
    r"@font-face|<font-face|\.woff2?\b|\.ttf\b|\.otf\b|data:font", re.IGNORECASE
)
#: The one reference out of a drawing the emitter writes: an item's `link`.
_LINK_ANCHOR: Final = re.compile(r'<a href="([^"]*)">')
_REFERENCE: Final = re.compile(r"\bhref=", re.IGNORECASE)


@dataclass(frozen=True)
class Violation:
    """One embedding-safety failure, named by the rule it broke."""

    rule: str
    detail: str

    def __str__(self) -> str:
        return f"{self.rule}: {self.detail}"


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def format_number(value: float) -> str:
    """One number, one spelling — the determinism criterion starts here.

    Every coordinate in the output goes through this function, so `-0.0`, `2.0`
    and `2.0000001` cannot come out as three different strings on three
    different runs.

    Raises:
        EmitError: the number is not finite. No reader draws `inf`, so a layout that
            overflowed is refused rather than written.
    """
    if not math.isfinite(value):
        raise EmitError(
            f"a coordinate came out as {value}: the document's numbers are too far apart in "
            f"size to draw. Change the unit so they are closer together."
        )
    text = f"{value:.{PRECISION}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _points(points: tuple[tuple[float, float], ...]) -> str:
    return " ".join(f"{format_number(x)},{format_number(y)}" for x, y in points)


def _path_data(points: tuple[tuple[float, float], ...], *, closed: bool) -> str:
    if not points:
        return ""
    head, *rest = points
    parts = [f"M {format_number(head[0])} {format_number(head[1])}"]
    parts += [f"L {format_number(x)} {format_number(y)}" for x, y in rest]
    if closed:
        parts.append("Z")
    return " ".join(parts)


# A parser normalises a literal tab, newline or carriage return in an attribute
# to a space, so they are written as character references to survive.
_ATTRIBUTE_ENTITIES: Final = {'"': "&quot;", "\t": "&#9;", "\n": "&#10;", "\r": "&#13;"}


def _attributes(pairs: list[tuple[str, str]]) -> str:
    return "".join(f' {name}="{escape(value, _ATTRIBUTE_ENTITIES)}"' for name, value in pairs)


def _font_family(stack: tuple[str, ...]) -> str:
    """A CSS font stack as an SVG attribute value.

    Single quotes around multi-word families, so the attribute itself can stay
    double-quoted and no escaping is needed for the common case.
    """
    return ", ".join(f"'{family}'" if " " in family else family for family in stack)


# ---------------------------------------------------------------------------
# Namespacing
# ---------------------------------------------------------------------------


def ink_inset(scene: Scene, theme: Theme, sketch_config: SketchConfig | None = None) -> float:
    """How far the ink reaches outside the scene's own extents.

    A stroke straddles the line it is drawn on, so a shape sitting flush against
    the edge of the drawing has half its outline outside it. A stack layer is the
    obvious case: it spans the full canvas width, so its left and right borders
    render at half the weight of its top and bottom, and the diagram looks like it
    has inconsistent line weights. It does not — half of two of them is simply
    missing.

    The answer is that the viewBox is the bounds of the *ink*, not of the
    geometry, so it is widened by half the heaviest stroke in the scene.
    """
    widths = [
        theme.role_for(primitive.role).stroke_width
        for primitive in scene.primitives
        if not isinstance(primitive, TextRun | TextLine)
    ]
    half = max(widths, default=0.0) / 2
    if sketch_config is None:
        return half
    # A sketched line strays from the exact one, and the canvas must not clip it.
    return half + sketch.max_reach(sketch_config.style.roughness)


def namespace_for(scene: Scene, theme: Theme, profile: str, sheet: Sheet | None = None) -> str:
    """A short id prefix, derived from what is being drawn.

    Derived rather than random for two reasons: the same document must render to
    the same bytes twice, and two *different* diagrams on one page must not
    collide. A content digest gives both at once.
    """
    digest = blake2b(digest_size=5)
    digest.update(_stable_repr((scene.width, scene.height, scene.title, scene.description)))
    for primitive in scene.primitives:
        digest.update(_stable_repr(primitive))
        if getattr(primitive, "strike", False):
            digest.update(b"|strike")
        if isinstance(primitive, TextRun) and primitive.opacity < 1:
            digest.update(f"|opacity {primitive.opacity}".encode())
        if isinstance(primitive, TextLine) and (primitive.paint or primitive.opacity < 1):
            digest.update(f"|paint {primitive.paint} {primitive.opacity}".encode())
        if isinstance(primitive, Ellipse) and primitive.fill:
            digest.update(f"|{primitive.fill}|{primitive.fill_colour}".encode())
    digest.update(f"{theme.name}|{profile}".encode())
    if sheet is not None:
        digest.update(_stable_repr(sheet))
    return f"ds{digest.hexdigest()}"


def _stable(value: object) -> object:
    """`value` with every float rounded to 6 places, recursively; strings untouched."""
    if isinstance(value, float):
        return round(value, 6) + 0.0  # `+ 0.0` turns -0.0 into 0.0
    if isinstance(value, (tuple, list)):
        return tuple(_stable(v) for v in value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        fields = [f for f in dataclasses.fields(value) if f.repr]
        return (type(value).__name__, *((f.name, _stable(getattr(value, f.name))) for f in fields))
    return value


def _stable_repr(value: object) -> bytes:
    """A `repr` of `value` that is the same on every platform.

    Trigonometry differs in the last bit between libm builds (glibc and Pyodide's
    wasm libm), which leaves the drawn coordinates identical but would change a
    digest taken at full precision. Only numbers are rounded, so two titles that
    differ only in a numeral ("Step 2", "Step 2.0") still get distinct digests.
    """
    return repr(_stable(value)).encode()


# ---------------------------------------------------------------------------
# Styling — the only place a theme value becomes an attribute
# ---------------------------------------------------------------------------


def _resolve(colour: str, theme: Theme, profile: str) -> str:
    """`currentColor` stays inherited inline, and becomes ink standalone."""
    if profile == "standalone" and colour == "currentColor":
        return theme.canvas.ink
    return colour


def _fill_paint(
    role: NodeRole,
    namespace: str,
    theme: Theme,
    profile: str,
    chosen: str = "",
    colour: str = "",
    patterns: Mapping[tuple[str, str], str] | None = None,
) -> str:
    """The paint for a closed figure. `chosen` is a fill the geometry asked for.

    A primitive may name its own fill pattern — see `Rect.fill` — and when it
    does it wins over its role's. Nothing else about the role is overridden: the
    stroke, the dash and the weight are still the role's, so a bar still looks
    like the thing it is a bar of.

    `colour` is the theme's colour for that fill, when it declares one. It
    selects a differently-painted copy of the same pattern, so two marks that
    differ in colour differ in hatch as well and the drawing survives being
    printed.
    """
    pattern = chosen or role.fill_pattern
    if pattern in PATTERN_FILLS:
        return f"url(#{_pattern_id(namespace, pattern, colour, patterns)})"
    if pattern == "solid":
        # `solid` is a legal entry in `[mark] fills`, so a mark can be a flat
        # wash rather than a hatch — and then the mark's own colour is the whole
        # of what tells it from its neighbour. The role's fill is the fallback,
        # for a shape that is filled because its *role* says so.
        return _resolve(colour or role.fill, theme, profile)
    return "none"


def _stroke_attributes(
    role: NodeRole | EdgeRole,
    theme: Theme,
    profile: str,
    *,
    solid: bool = False,
    started_at: float = 0.0,
) -> list[tuple[str, str]]:
    """`solid` drops the dash: an end treatment is a mark, not a length of line.

    A dash pattern is a rhythm along a line, and an open head is two strokes a
    head-length long — so the pattern chops the head into pieces and a `weak`
    edge arrives with four disconnected marks where its arrow should be. The head
    says *which way*, and it has to be whole to say it.

    `started_at` continues that rhythm across a break. A dash pattern restarts at
    the beginning of every `<path>`, so a dashed line the clearance pass cut into
    three to let a label through came out as three separate rhythms. Offsetting
    each piece by how far along the original stroke it began makes the dashes
    after the gap fall where they would have fallen without it — see
    `Path.started_at`.
    """
    attributes = [
        ("stroke", _resolve(role.stroke, theme, profile)),
        ("stroke-width", format_number(role.stroke_width)),
    ]
    if role.dash != "none" and not solid:
        attributes.append(("stroke-dasharray", role.dash))
        if started_at:
            attributes.append(("stroke-dashoffset", format_number(started_at)))
    return attributes


def _shape_attributes(
    primitive: Primitive,
    role: NodeRole | EdgeRole,
    namespace: str,
    theme: Theme,
    profile: str,
    patterns: Mapping[tuple[str, str], str] | None = None,
) -> list[tuple[str, str]]:
    """Paint for one shape, decided by its role's kind.

    An edge role on a closed figure is an arrow head: filled with the edge's own
    colour and not stroked, so a head is the same weight as its shaft whatever
    the theme says. An edge role on an open figure is the shaft itself.

    A `Polygon` that says it is a region is filled and not outlined — see
    `Polygon.region`. The theme still chooses the fill; what the geometry decides
    is only that this figure has no boundary worth drawing.
    """
    if isinstance(role, EdgeRole):
        if isinstance(primitive, Polygon) or (isinstance(primitive, Path) and primitive.closed):
            return [("fill", _resolve(role.stroke, theme, profile)), ("stroke", "none")]
        head = isinstance(primitive, Path) and primitive.marker
        offset = primitive.started_at if isinstance(primitive, Path) else 0.0
        return [
            ("fill", "none"),
            *_stroke_attributes(role, theme, profile, solid=head, started_at=offset),
        ]
    fill = (
        "fill",
        _fill_paint(
            role,
            namespace,
            theme,
            profile,
            getattr(primitive, "fill", ""),
            getattr(primitive, "fill_colour", ""),
            patterns,
        ),
    )
    paints = [fill]
    if (
        isinstance(primitive, Polygon | Rect | Ellipse)
        and primitive.fill_opacity < 1
        and fill[1] != "none"
    ):
        paints.append(("fill-opacity", format_number(primitive.fill_opacity)))
    if isinstance(primitive, Polygon) and primitive.region:
        return [*paints, ("stroke", "none")]
    return [*paints, *_stroke_attributes(role, theme, profile)]


# ---------------------------------------------------------------------------
# Elements
# ---------------------------------------------------------------------------


def _element(
    primitive: Primitive,
    namespace: str,
    theme: Theme,
    profile: str,
    patterns: Mapping[tuple[str, str], str] | None = None,
    *,
    items: bool = False,
    links: Mapping[str, str] | None = None,
) -> str:
    return _tagged(
        _bare_element(primitive, namespace, theme, profile, patterns), primitive, items, links
    )


def _tagged(
    element: str, primitive: Primitive, items: bool, links: Mapping[str, str] | None
) -> str:
    """`element` with its item's `data-ds-*` attributes and link, when it has an item."""
    if primitive.item is None:
        return element
    if items:
        name_end = element.index(" ")
        element = (
            element[:name_end] + _attributes(_item_attributes(primitive.item)) + element[name_end:]
        )
    link = links.get(primitive.item.key) if links else None
    if link is None:
        return element
    return f"<a{_attributes([('href', link)])}>{element}</a>"


def _item_attributes(item: Item) -> list[tuple[str, str]]:
    pairs = [("data-ds-item", item.key)]
    if item.ends is not None:
        pairs += [("data-ds-from", item.ends[0]), ("data-ds-to", item.ends[1])]
        if item.more:
            pairs.append(("data-ds-also", json.dumps(list(item.more), ensure_ascii=False)))
    if item.touches:
        pairs.append(("data-ds-with", json.dumps(list(item.touches), ensure_ascii=False)))
    return pairs


def _bare_element(
    primitive: Primitive,
    namespace: str,
    theme: Theme,
    profile: str,
    patterns: Mapping[tuple[str, str], str] | None = None,
) -> str:
    role = theme.role_for(primitive.role)

    if isinstance(primitive, TextRun):
        return _text_element(primitive, theme, profile)

    if isinstance(primitive, TextLine):
        return _text_line_element(primitive, theme, profile)

    paint = _shape_attributes(primitive, role, namespace, theme, profile, patterns)

    if isinstance(primitive, Rect):
        # A rectangle may only stand for a role the theme draws as one. Drawing a
        # `decision` as a rect is silent and looks like a rendering bug — it
        # produces a box sized for a diamond's inscribed rectangle, so the label
        # floats in a lot of empty space. It happened, in T7's spike harness,
        # and survived review; hence a check rather than a convention.
        if isinstance(role, NodeRole) and role.shape not in ("rect", "pill", "subroutine"):
            raise EmitError(
                f"a Rect is tagged with role {primitive.role!r}, which theme "
                f"{theme.name!r} draws as a {role.shape!r}. Build shapes with "
                f"drawspec.kinds.common.box_primitives, which reads the shape from "
                f"the role."
            )
        geometry = [
            ("x", format_number(primitive.x)),
            ("y", format_number(primitive.y)),
            ("width", format_number(primitive.width)),
            ("height", format_number(primitive.height)),
        ]
        # Corner treatment is a theme constant applied to every box, except that
        # a `pill` role is a box rounded until it stops looking like one.
        shape = role.shape if isinstance(role, NodeRole) else "rect"
        radius = primitive.height / 2 if shape == "pill" else theme.box.corner_radius
        if radius:
            geometry.append(("rx", format_number(radius)))
        return f"<rect{_attributes([*geometry, *paint])}/>"

    if isinstance(primitive, Ellipse):
        geometry = [
            ("cx", format_number(primitive.cx)),
            ("cy", format_number(primitive.cy)),
            ("rx", format_number(primitive.rx)),
            ("ry", format_number(primitive.ry)),
        ]
        return f"<ellipse{_attributes([*geometry, *paint])}/>"

    if isinstance(primitive, Polygon):
        return f"<polygon{_attributes([('points', _points(primitive.points)), *paint])}/>"

    if isinstance(primitive, Path):
        data = _path_data(primitive.points, closed=primitive.closed)
        return f"<path{_attributes([('d', data), *paint])}/>"

    raise EmitError(f"unknown scene primitive {type(primitive).__name__}")


# ---------------------------------------------------------------------------
# Sketch
# ---------------------------------------------------------------------------

#: A filled ellipse no wider than this (a state machine's start, the centre of its
#: end) is filled the way a hand fills a dot: a spiral scribble, not a coat.
SKETCH_DOT: Final = 8.0

#: Corners rounder than this stay round in a sketch; tighter ones become crossing
#: corners, which is how a pen draws a box.
SKETCH_ROUND: Final = 6.0

#: An arrow head or other marker moves by at most this, so a head stays a head.
SKETCH_MARKER: Final = 0.4

#: Edge shafts and tails are drawn this much less rough than outlines: a route
#: must still be followable.
SKETCH_EDGE: Final = 0.6

#: Two sides closer than this at both ends are one side. Shared sides meet to
#: within rounding; rounding to a grid instead would split a side whose ends sit
#: on a grid boundary differently under another libm (Pyodide's).
SIDE_TOLERANCE: Final = 0.05


class _Sides:
    """Straight sides, the same whichever way they were drawn."""

    def __init__(self) -> None:
        self._sides: list[tuple[sketch.Point, sketch.Point]] = []

    def add(self, a: sketch.Point, b: sketch.Point) -> None:
        self._sides.append((a, b))

    def has(self, a: sketch.Point, b: sketch.Point) -> bool:
        def near(p: sketch.Point, q: sketch.Point) -> bool:
            return abs(p[0] - q[0]) <= SIDE_TOLERANCE and abs(p[1] - q[1]) <= SIDE_TOLERANCE

        return any(
            (near(a, c) and near(b, d)) or (near(a, d) and near(b, c)) for c, d in self._sides
        )


def _path(data: str, *paint: tuple[str, str]) -> str:
    return f"<path{_attributes([('d', data), *paint])}/>"


def _rounded(x: float, y: float, w: float, h: float, rx: float, ry: float) -> list[sketch.Point]:
    """A rounded rectangle's outline, its corners as short arcs."""
    corners = (
        (x + w - rx, y + ry, -90),
        (x + w - rx, y + h - ry, 0),
        (x + rx, y + h - ry, 90),
        (x + rx, y + ry, 180),
    )
    points: list[sketch.Point] = []
    for cx, cy, start in corners:
        for step in range(5):
            angle = math.radians(start + 22.5 * step)
            points.append((cx + rx * math.cos(angle), cy + ry * math.sin(angle)))
    return points


def outline(primitive: Primitive, theme: Theme) -> tuple[list[tuple[float, float]], bool]:
    """A shape's border as points, and whether it closes back to the first one.

    What a tool needs to trace, fill, grow or reshape any shape of a scene without
    knowing which kind of primitive it is, one added later included. A box has the
    theme's corners. `theme` is the fitted one, `scene_document(...).theme`.

    Raises:
        TypeError: text, which has no outline.
    """
    if isinstance(primitive, TextRun | TextLine):
        raise TypeError(f"a {type(primitive).__name__} is text and has no outline")
    points = _outline(primitive, theme.role_for(primitive.role), theme, exact=True)
    return points, _closed(primitive)


def _outline(
    primitive: Primitive,
    role: NodeRole | EdgeRole,
    theme: Theme,
    exact: bool = False,
) -> list[sketch.Point]:
    """The outline a primitive's ink follows, as points.

    A hand squares a small corner and keeps the others circular; `exact` gives the
    corners an SVG renderer draws, which limits each radius to its own half side.
    """
    if isinstance(primitive, Rect):
        shape = role.shape if isinstance(role, NodeRole) else "rect"
        radius = primitive.height / 2 if shape == "pill" else theme.box.corner_radius
        x, y, w, h = primitive.x, primitive.y, primitive.width, primitive.height
        if exact and radius > 0:
            return _rounded(x, y, w, h, min(radius, w / 2), min(radius, h / 2))
        if radius > 0 and (radius >= SKETCH_ROUND or shape == "pill"):
            radius = min(radius, w / 2, h / 2)
            return _rounded(x, y, w, h, radius, radius)
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    if isinstance(primitive, Ellipse):
        count = max(16, math.ceil(math.tau * max(primitive.rx, primitive.ry) / sketch.STEP))
        return [
            (
                primitive.cx + primitive.rx * math.cos(math.tau * i / count),
                primitive.cy + primitive.ry * math.sin(math.tau * i / count),
            )
            for i in range(count)
        ]
    return list(primitive.points)  # type: ignore[attr-defined]


def _closed(primitive: Primitive) -> bool:
    return not isinstance(primitive, Path) or primitive.closed


def _solid_sides(
    scene: Scene,
    theme: Theme,
    namespace: str,
    profile: str,
    patterns: Mapping[tuple[str, str], str] | None,
) -> _Sides:
    """The straight sides of every closed, solid-stroked shape: a dashed neighbour
    leaves a shared side to them, so it is never drawn half dotted."""
    sides = _Sides()
    for primitive in scene.primitives:
        if isinstance(primitive, TextRun | TextLine | Ellipse) or not _closed(primitive):
            continue
        role = theme.role_for(primitive.role)
        paint = dict(_shape_attributes(primitive, role, namespace, theme, profile, patterns))
        if paint.get("stroke", "none") == "none" or "stroke-dasharray" in paint:
            continue
        for run in sketch.strokes(_outline(primitive, role, theme), closed=True):
            if len(run) == 2:
                sides.add(run[0], run[1])
    return sides


def _straight(points: Sequence[sketch.Point], closed: bool) -> str:
    data = "M " + " L ".join(f"{format_number(x)} {format_number(y)}" for x, y in points)
    return data + (" Z" if closed else "")


def _sketched(
    primitive: Primitive,
    namespace: str,
    theme: Theme,
    profile: str,
    patterns: Mapping[tuple[str, str], str] | None,
    config: SketchConfig,
    solid: _Sides,
    drawn: _Sides,
) -> tuple[list[str], list[str]]:
    """One primitive drawn by hand: its elements for the fill layer and the ink layer.

    Every fill goes under every stroke (`emit` writes the layers in that order), so
    no fill ever hides a line. A side another shape has already drawn is not drawn
    again, and a dashed shape leaves a side it shares with a solid one to that one.
    """
    role = theme.role_for(primitive.role)
    paint = _shape_attributes(primitive, role, namespace, theme, profile, patterns)
    values = dict(paint)
    fill, stroke = values.get("fill", "none"), values.get("stroke", "none")
    style = config.style
    outline = _outline(primitive, role, theme)
    closed = _closed(primitive)
    rand = sketch.rng(config.seed, type(primitive).__name__, primitive.role, tuple(outline))
    fills: list[str] = []
    inks: list[str] = []

    if isinstance(role, EdgeRole) and fill != "none":
        # An arrow head: filled with the edge's colour, nudged, never wobbled.
        nudged = [
            (x + rand.uniform(-1, 1) * SKETCH_MARKER, y + rand.uniform(-1, 1) * SKETCH_MARKER)
            for x, y in outline
        ]
        inks.append(_path(_straight(nudged, True), *paint))
        return fills, inks

    fill_paint = [pair for pair in paint if pair[0] in ("fill", "fill-opacity")]
    stroke_paint = [pair for pair in paint if pair[0] not in ("fill", "fill-opacity")]
    if (
        isinstance(primitive, Ellipse)
        and max(primitive.rx, primitive.ry) <= SKETCH_DOT
        and fill not in ("none", "")
        and not fill.startswith("url(")
        and "fill-opacity" not in values
    ):
        scribble, pen = sketch.dot_scribble(
            primitive.cx, primitive.cy, min(primitive.rx, primitive.ry), rand
        )
        pen_paint = [("fill", "none"), ("stroke", fill), ("stroke-width", format_number(pen))]
        inks.append(_path(sketch.path_data(scribble), *pen_paint, *_ROUND))
        # Whether a ring follows depends on the role's shape, never on whether
        # two colours happen to match: a colour-only variant must draw the same paths.
        if stroke == "none":
            return fills, inks
    elif fill != "none":
        fills += _sketch_fill(outline, fill_paint, style, rand)

    if stroke == "none":
        return fills, inks
    width = float(values.get("stroke-width", "1"))
    dashed = "stroke-dasharray" in values
    edge = isinstance(role, EdgeRole)
    if edge and isinstance(primitive, Path) and primitive.marker:
        nudged = [
            (x + rand.uniform(-1, 1) * SKETCH_MARKER, y + rand.uniform(-1, 1) * SKETCH_MARKER)
            for x, y in outline
        ]
        inks.append(_path(_straight(nudged, closed), ("fill", "none"), *stroke_paint, *_ROUND))
        return fills, inks
    roughness = style.roughness * (SKETCH_EDGE if edge else 1)
    if isinstance(primitive, Ellipse):
        lines = [
            sketch.rough_loop(
                primitive.cx, primitive.cy, primitive.rx, primitive.ry, roughness, rand
            )
        ]
    else:
        lines = []
        for run in sketch.strokes(outline, closed=closed, split=closed):
            if closed and len(run) == 2:
                if drawn.has(*run) or (dashed and solid.has(*run)):
                    continue
                drawn.add(*run)
            lines.append(sketch.rough_stroke(run, roughness, rand))
    for line in lines:
        passes = [line]
        again = sketch.repass(line, width, style.repass, style.repass_min, rand)
        if again is not None:
            passes.append(again)
        for drawn_line in passes:
            if style.line == "ink" and not dashed:
                body = sketch.ink_outline(drawn_line, width, rand)
                ink = [("fill", stroke), ("stroke", "none")]
                inks.append(_path(sketch.path_data(body, closed=True), *ink))
            else:
                inks.append(
                    _path(sketch.path_data(drawn_line), ("fill", "none"), *stroke_paint, *_ROUND)
                )
    return fills, inks


#: How wide a hachure stroke is: a fill, so lighter than any outline.
HACHURE_WIDTH: Final = 1.0


def _sketch_fill(
    outline: Sequence[sketch.Point],
    paint: list[tuple[str, str]],
    style: SketchStyle,
    rand: random.Random,
) -> list[str]:
    """A fill painted by hand, never exactly inside its outline.

    A solid becomes hachure when the theme says so and the shape is big enough to
    take it; everything else (pattern fills, container washes, small shapes and
    `paint`) is one flat coat with a ragged edge, a wash at 0.4 of the amount so
    a group box stays quiet.
    """
    values = dict(paint)
    fill = values["fill"]
    xs = [x for x, _ in outline]
    ys = [y for _, y in outline]
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    wash = "fill-opacity" in values
    solid = not fill.startswith("url(")
    if solid and not wash and style.fill == "hachure" and min(width, height) > sketch.HACHURE_MIN:
        pen = [("fill", "none"), ("stroke", fill), ("stroke-width", format_number(HACHURE_WIDTH))]
        return [
            _path(sketch.path_data(line), *pen, *_ROUND)
            for line in sketch.hachure(outline, style.hachure_gap, style.roughness, rand)
        ]
    amount = sketch.paint_amount(width, height) * (0.4 if wash else 1.0)
    edge = sketch.painted(outline, amount, rand)
    return [_path(_straight(edge, True), *paint, ("stroke", "none"))]


#: A pen's ends and joins are round.
_ROUND: Final = (("stroke-linecap", "round"), ("stroke-linejoin", "round"))


def _text_element(run: TextRun, theme: Theme, profile: str) -> str:
    """One text run.

    Positioned by its baseline rather than by `dominant-baseline`, which renderers
    disagree about: the vertical centring in T6 computes the baseline from the
    font's own ascent and descent, so the answer is drawspec's and not the
    viewer's.
    """
    attributes = [
        ("x", format_number(run.x)),
        ("y", format_number(run.y)),
        ("font-family", _font_family(theme.font.stacks()[run.font])),
        ("font-size", format_number(run.size or theme.scale[run.level])),
        ("fill", _resolve(run.paint or "currentColor", theme, profile)),
    ]
    if run.opacity < 1:
        attributes.append(("fill-opacity", format_number(run.opacity)))
    if run.weight != "normal":
        attributes.append(("font-weight", run.weight))
    if run.anchor != "start":
        attributes.append(("text-anchor", run.anchor))
    if run.rotate:
        attributes.append(
            (
                "transform",
                f"rotate({format_number(run.rotate)} "
                f"{format_number(run.x)} {format_number(run.y)})",
            )
        )
    words = escape(run.text)
    if run.font != "mono" and has_maths(run.text):
        size = run.size or theme.scale[run.level]
        words, _ = _maths_spans(run.text, [], run.weight, size, theme, 0.0)
    return f"<text{_attributes(attributes)}>{words}</text>"


def _maths_spans(
    text: str,
    around: list[tuple[str, str]],
    weight: str,
    size: float,
    theme: Theme,
    sunk: float,
    *,
    literal: bool = False,
) -> tuple[str, float]:
    """`text` with its `$...$` maths as spans of their own, in the maths face.

    `around` is what the plain runs carry. `dy` moves everything after it, so `sunk`,
    how far below the baseline the line stands, comes in and goes out: the next span
    of the line is the one that climbs back. `literal` text (code) has no maths of its
    own, and comes here only to climb back.
    """
    family = _font_family(theme.font.stacks()[MATH_ROLE])
    out: list[str] = []
    for piece in (Piece(text),) if literal else pieces(text, bold=weight == "bold"):
        attributes = [] if piece.maths else list(around)
        if piece.maths:
            attributes.append(("font-family", family))
            if piece.scale != 1:
                attributes.append(("font-size", format_number(piece.scale * size)))
            # The bold and the slant are in the characters: asking again would fake them.
            attributes += [("font-weight", "normal"), ("font-style", "normal")]
        shift = piece.shift * size
        if format_number(shift - sunk) != "0":
            attributes.append(("dy", format_number(shift - sunk)))
        sunk = shift
        words = escape(piece.text)
        out.append(f"<tspan{_attributes(attributes)}>{words}</tspan>" if attributes else words)
    return "".join(out), sunk


def _text_line_element(line: TextLine, theme: Theme, profile: str) -> str:
    """One line of text: anchored once, its spans laid out by the renderer.

    The spans carry no coordinates, which is the entire point — see `TextLine`.
    A single-span line still goes out as one `<tspan>` rather than as bare text,
    so a line's markup does not change shape when an author adds a `**bold**`
    word to it, and two renders of the same words differ only where the words do.
    """
    attributes = [
        ("x", format_number(line.x)),
        ("y", format_number(line.y)),
        ("font-family", _font_family(theme.font.stacks()[_line_font(line)])),
        ("font-size", format_number(theme.scale[line.level])),
        ("fill", _resolve(line.paint or "currentColor", theme, profile)),
    ]
    if line.opacity < 1:
        attributes.append(("fill-opacity", format_number(line.opacity)))
    if line.anchor != "start":
        attributes.append(("text-anchor", line.anchor))
    if line.strike:
        attributes.append(("text-decoration", "line-through"))
    if line.rotate:
        attributes.append(
            (
                "transform",
                f"rotate({format_number(line.rotate)} "
                f"{format_number(line.x)} {format_number(line.y)})",
            )
        )

    spans = []
    sunk = 0.0  # how far below the baseline the last script left the line
    for span in line.spans:
        if not span.text:
            continue
        span_attributes: list[tuple[str, str]] = []
        if theme.font.stacks()[span.font] != theme.font.stacks()[_line_font(line)]:
            span_attributes.append(("font-family", _font_family(theme.font.stacks()[span.font])))
        if span.weight != "normal":
            span_attributes.append(("font-weight", span.weight))
        if span.style != "normal":
            span_attributes.append(("font-style", span.style))
        if sunk or (span.font != "mono" and has_maths(span.text)):
            words, sunk = _maths_spans(
                span.text,
                span_attributes,
                span.weight,
                theme.scale[line.level],
                theme,
                sunk,
                literal=span.font == "mono",
            )
            spans.append(words)
            continue
        spans.append(f"<tspan{_attributes(span_attributes)}>{escape(span.text)}</tspan>")
    return f"<text{_attributes(attributes)}>{''.join(spans)}</text>"


def _line_font(line: TextLine) -> str:
    """The family the line is set in — its first span's, which is its voice."""
    return line.spans[0].font if line.spans else "sans"


#: The fill patterns that are drawn as a `<pattern>`. `none` and `solid` are
#: paint rather than pattern, so they are not here.
PATTERN_FILLS: Final = ("hatch", "dots", "cross", "grid")

#: What each pattern is made of, and the tile it repeats on.
#:
#: Kept faint on purpose — a fill that competes with the text on top of it makes
#: the text illegible, which was the single loudest complaint about the
#: hand-drawn originals ("the hatching is too strong and it is hard to read
#: *client*"). Opacity is not a colour, so this does not smuggle a value past the
#: theme.
#:
#: **The tile sizes differ, and that is the point.** All four used to repeat on
#: the same four-unit square, which left them differing only by motif — one
#: diagonal, two diagonals, two orthogonals, a dot — at a third opacity, in a
#: cell an inch wide. The corpus review's verdict was "I can't differentiate the
#: three colors", twice, and it was right: at that size and that contrast, four
#: fine textures on one grid are one texture. Density is the channel a reader
#: actually reads at a glance, so each now has its own: dots are sparse and
#: round, hatch is a medium diagonal, grid is coarse and square, cross is the
#: fine one. Motif *and* spacing, so no two are alike in either.
_PATTERN_BODIES: Final = {
    "dots": ('<circle cx="3" cy="3" r="1.1" fill="{ink}" fill-opacity="0.4"/>', 7),
    "hatch": ('<path d="M 0 5 L 5 0" stroke="{ink}" stroke-width="0.7" stroke-opacity="0.4"/>', 5),
    "grid": (
        '<path d="M 0 0 L 0 9 M 0 0 L 9 0" stroke="{ink}" stroke-width="0.6" '
        'stroke-opacity="0.35"/>',
        9,
    ),
    "cross": (
        '<path d="M 0 3 L 3 0 M 0 0 L 3 3" stroke="{ink}" stroke-width="0.45" '
        'stroke-opacity="0.3"/>',
        3,
    ),
}


def _pattern_id(
    namespace: str,
    pattern: str,
    colour: str,
    patterns: Mapping[tuple[str, str], str] | None = None,
) -> str:
    """The id of one pattern in one colour. Derived, so the same pair is one def.

    `patterns`, when given, names each pair by the order it is first used in
    instead — see `ordinal_patterns`.
    """
    if patterns is not None:
        return patterns[(pattern, colour)]
    if not colour:
        return f"{namespace}-{pattern}"
    return f"{namespace}-{pattern}-{colour.lstrip('#')}"


def _pattern_wanted(scene: Scene, theme: Theme) -> list[tuple[str, str]]:
    """Each (pattern, colour) pair the scene fills with, in the order first used."""
    wanted: dict[tuple[str, str], None] = {}
    for primitive in scene.primitives:
        role = theme.role_for(primitive.role)
        if not isinstance(role, NodeRole):
            continue
        pattern = getattr(primitive, "fill", "") or role.fill_pattern
        if pattern in PATTERN_FILLS:
            wanted.setdefault((pattern, getattr(primitive, "fill_colour", "")), None)
    return list(wanted)


def ordinal_patterns(scene: Scene, theme: Theme, namespace: str) -> dict[tuple[str, str], str]:
    """Pattern ids by first use — `{namespace}-p0`, `-p1`, … — not by colour.

    The default id carries the colour, which is right for one theme and wrong
    for several: the same hatch in two themes' inks would get two ids and sort
    differently, and the drawings would differ in more than their colours. Named
    by position, the n-th pattern is the n-th pattern in every theme, and only
    its paint changes — which is what `drawspec.variants` needs to merge them.
    """
    return {
        pair: f"{namespace}-p{index}" for index, pair in enumerate(_pattern_wanted(scene, theme))
    }


def _pattern_definitions(
    scene: Scene,
    namespace: str,
    theme: Theme,
    profile: str,
    patterns: Mapping[tuple[str, str], str] | None = None,
) -> list[str]:
    """`<pattern>` defs for the fill patterns this scene actually uses.

    Kept soft on purpose: a hatch that competes with the text on top of it makes
    the text illegible, so the strokes are thin and part-transparent. Opacity is
    not a colour, so this does not smuggle a value past the theme.

    One def per *pattern and colour*, because a theme that declares mark colours
    wants the same hatch in three inks — and a pattern is painted where it is
    defined, not where it is used.
    """
    wanted = list(patterns) if patterns is not None else sorted(_pattern_wanted(scene, theme))
    definitions = []
    for pattern, colour in wanted:
        template, tile = _PATTERN_BODIES[pattern]
        body = template.format(ink=_resolve(colour or "currentColor", theme, profile))
        definitions.append(
            f'<pattern id="{_pattern_id(namespace, pattern, colour, patterns)}" width="{tile}" '
            f'height="{tile}" patternUnits="userSpaceOnUse">{body}</pattern>'
        )
    return definitions


# ---------------------------------------------------------------------------
# The emitter
# ---------------------------------------------------------------------------


def emit(
    scene: Scene,
    theme: Theme | str | None = None,
    profile: str = "inline",
    *,
    namespace: str | None = None,
    sheet: Sheet | None = None,
    ordinal: bool = False,
    items: bool = False,
    links: Mapping[str, str] | None = None,
    sketch: SketchConfig | None = None,
) -> str:
    """Serialise `scene` to SVG under `profile`, styled by `theme`.

    `sheet` is drawing-sheet furniture laid out by `drawspec.sheet.around`, drawn
    under the drawing in the `standalone` profile and ignored in `inline`.
    `ordinal` names fill patterns by first use rather than by colour — see
    `ordinal_patterns`; a multi-theme render needs it and nothing else does.
    `items` writes `data-ds-item` (and an edge's `data-ds-from`/`data-ds-to`) on
    each element drawn for a source item, for a script to find; off by default,
    so the SVG is otherwise unchanged.
    `links` maps an item's key to its `link` (`Document.links`): each element
    drawn for that item is wrapped in an `<a href>` to it, with or without `items`.
    `sketch` draws the scene by hand with that seed (see `drawspec.sketch`); None,
    the default, is the exact drawing.

    Raises:
        EmitError: a primitive names a role the theme does not declare, a link
            is one a document's `link` may not be, or the SVG failed its own
            embedding-safety check.
        ValueError: `profile` is not one of `PROFILES`.
    """
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}; expected one of {', '.join(PROFILES)}")
    for key, link in (links or {}).items():
        if link is not None and (refusal := link_refusal(link)):
            raise EmitError(f"link for {key!r}: {refusal}")
    resolved_theme = theme if isinstance(theme, Theme) else load_theme(theme)

    undeclared = sorted(role for role in scene.roles() if not resolved_theme.declares(role))
    if undeclared:
        raise EmitError(
            f"scene uses role{'s' if len(undeclared) > 1 else ''} "
            f"{', '.join(repr(role) for role in undeclared)}, which theme "
            f"{resolved_theme.name!r} does not declare. A primitive the theme cannot "
            f"style is a programming error in the rendering family that produced it."
        )

    if profile != "standalone":
        sheet = None
    prefix = namespace or namespace_for(scene, resolved_theme, profile, sheet)

    # The viewBox is the bounds of the ink, so a shape flush against the edge of
    # the drawing keeps its whole outline instead of half of it.
    inset = ink_inset(scene, resolved_theme, sketch)
    box_width = scene.width + inset * 2
    box_height = scene.height + inset * 2

    root = [
        ("xmlns", "http://www.w3.org/2000/svg"),
        (
            "viewBox",
            f"{format_number(-inset)} {format_number(-inset)} "
            f"{format_number(box_width)} {format_number(box_height)}",
        ),
    ]
    if profile == "standalone":
        # Nothing to scale against in a linked file or a PDF converter, so the
        # drawing states its own size.
        root += [("width", format_number(box_width)), ("height", format_number(box_height))]
    root.append(("role", "img"))
    if sketch is not None:
        # A sketch is random unless seeded, so the seed it drew is kept: a bug
        # report, or a drawing someone liked, can then be drawn again.
        root.append(("data-ds-seed", str(sketch.seed)))

    labels = []
    if scene.title:
        labels.append(f"{prefix}-title")
    if scene.description:
        labels.append(f"{prefix}-desc")
    if labels:
        root.append(("aria-labelledby", " ".join(labels)))

    body: list[str] = []
    if scene.title:
        body.append(f'<title id="{prefix}-title">{escape(plain_maths(scene.title))}</title>')
    if scene.description:
        body.append(f'<desc id="{prefix}-desc">{escape(plain_maths(scene.description))}</desc>')

    if sheet is not None:
        canvas = resolved_theme.canvas
        palette = Palette(
            ground=canvas.ground,
            ink=canvas.ink,
            soft=canvas.rule or canvas.ink,
            grid=canvas.rule or canvas.ink,
            accent=canvas.accent or canvas.ink,
        )
        family = _font_family(resolved_theme.font.stacks()["mono"])
        body.append(sheet.drawn(prefix, palette, family, bleed=inset))

    if profile == "standalone":
        # A linked file cannot count on its reader having the hand or maths faces.
        body.append(font_faces(_embedded_text(scene, resolved_theme)))

    patterns = ordinal_patterns(scene, resolved_theme, prefix) if ordinal else None
    definitions = _pattern_definitions(scene, prefix, resolved_theme, profile, patterns)
    if definitions:
        body.append("<defs>" + "".join(definitions) + "</defs>")

    if sketch is None:
        drawn = [
            (
                primitive.item,
                _element(
                    primitive, prefix, resolved_theme, profile, patterns, items=items, links=links
                ),
            )
            for primitive in scene.primitives
        ]
    else:
        drawn = _sketch_layers(
            scene, prefix, resolved_theme, profile, patterns, sketch, items, links
        )
    body += _grouped(drawn, data_ids(scene))

    svg = f"<svg{_attributes(root)}>" + "".join(body) + "</svg>"

    violations = check_embedding_safety(svg, resolved_theme, profile, namespace=prefix)
    if violations:
        raise EmitError(
            "the emitted SVG failed its own embedding-safety check: "
            + "; ".join(str(violation) for violation in violations)
        )
    return svg


def data_ids(scene: Scene) -> dict[str, str]:
    """Each item's `data-id`, by item key: unique in the drawing.

    The id is the item's own (`Item.id`). When two items would share one, as two
    edges between the same pair of nodes do, the later ones take `#2`, `#3`, … in
    drawing order, so a script can still tell them apart; a written id is served
    before a derived one (`Item.derived`), so it keeps its name. An item another is
    drawn within takes its id before that one, even when nothing is drawn for it alone.
    """
    items: dict[str, Item] = {}
    for primitive in scene.primitives:
        for item in primitive.item.chain() if primitive.item else ():
            if item.id:
                items.setdefault(item.key, item)
    found: dict[str, str] = {}
    used: set[str] = set()
    # Written ids first, so a derived `<from>-><to>` never takes a written name.
    for item in sorted(items.values(), key=lambda each: each.derived):
        base = item.id or ""
        data_id, count = base, 1
        while data_id in used:
            count += 1
            data_id = f"{base}#{count}"
        found[item.key] = data_id
        used.add(data_id)
    return found


def _grouped(drawn: Sequence[tuple[Item | None, str]], ids: Mapping[str, str]) -> list[str]:
    """Each run of elements drawn for one item, wrapped in `<g data-id>`.

    Only consecutive elements share a group, so the paint order is the scene's.
    An item drawn in more than one stretch (an edge's label over the nodes, a
    sketch's fills under its lines) has one group per stretch, all with its id.
    An item drawn within another (`Item.within`) has its group inside that one's.
    """
    out: list[str] = []
    open_ids: list[str] = []
    for item, element in drawn:
        path = (
            [ids[each.key] for each in item.chain() if each.id and each.key in ids]
            if item is not None
            else []
        )
        shared = 0
        while shared < min(len(open_ids), len(path)) and open_ids[shared] == path[shared]:
            shared += 1
        out.extend("</g>" for _ in open_ids[shared:])
        out.extend(f"<g{_attributes([('data-id', data_id)])}>" for data_id in path[shared:])
        open_ids = path
        out.append(element)
    out.extend("</g>" for _ in open_ids)
    return out


def _embedded_text(scene: Scene, theme: Theme) -> dict[tuple[str, str], list[str]]:
    """The text set in each face a file carries with it, by (family, weight)."""
    stacks = theme.font.stacks()
    used: dict[tuple[str, str], list[str]] = {}
    for primitive in scene.primitives:
        if isinstance(primitive, TextRun):
            texts = [(primitive.font, primitive.weight, primitive.text)]
        elif isinstance(primitive, TextLine):
            texts = [(span.font, span.weight, span.text) for span in primitive.spans]
        else:
            continue
        for font, weight, text in texts:
            runs = pieces(text, bold=weight == "bold") if font != "mono" else (Piece(text),)
            for run in runs:
                stack = stacks[MATH_ROLE if run.maths else font]
                face = (stack[0] if stack else "", "normal" if run.maths else weight)
                if run.maths and MATH_FAMILY in stack:
                    # Wherever it stands: a reader without the families before it needs it.
                    face = (MATH_FAMILY, "normal")
                if face in EMBEDDED_FACES:
                    used.setdefault(face, []).append(run.text)
    return used


def _sketch_layers(
    scene: Scene,
    namespace: str,
    theme: Theme,
    profile: str,
    patterns: Mapping[tuple[str, str], str] | None,
    config: SketchConfig,
    items: bool,
    links: Mapping[str, str] | None,
) -> list[tuple[Item | None, str]]:
    """The scene drawn by hand, in three layers: fills, then strokes, then text.

    As if coloured in before the lines were drawn: no fill hides a line, a
    neighbour's included. Within a layer the scene's own order holds. Every
    element drawn for an item carries its `data-ds-*` attributes and link.
    """
    solid = _solid_sides(scene, theme, namespace, profile, patterns)
    drawn = _Sides()
    fills: list[tuple[Item | None, str]] = []
    inks: list[tuple[Item | None, str]] = []
    texts: list[tuple[Item | None, str]] = []
    for primitive in scene.primitives:
        if isinstance(primitive, TextRun | TextLine):
            texts.append(
                (
                    primitive.item,
                    _element(
                        primitive, namespace, theme, profile, patterns, items=items, links=links
                    ),
                )
            )
            continue
        under, over = _sketched(
            primitive, namespace, theme, profile, patterns, config, solid, drawn
        )
        fills += [(primitive.item, _tagged(element, primitive, items, links)) for element in under]
        inks += [(primitive.item, _tagged(element, primitive, items, links)) for element in over]
    return [*fills, *inks, *texts]


# ---------------------------------------------------------------------------
# The output validator
# ---------------------------------------------------------------------------


def check_embedding_safety(
    svg: str,
    theme: Theme,
    profile: str = "inline",
    *,
    namespace: str | None = None,
    variants: Sequence[Theme] = (),
) -> tuple[Violation, ...]:
    """Every embedding-safety rule, measured on finished SVG.

    Run per profile rather than aggregated across profiles: `standalone` is
    exercised less than `inline`, and summing the two is how an unresolved
    `currentColor` reaches a PDF.

    Args:
        namespace: the id prefix every id must carry. When omitted it is taken
            from the first id in the document, which is what checking someone
            else's SVG looks like.
        variants: the other themes of a multi-theme drawing (see
            `drawspec.variants`). Their colours are allowed too, and so is the one
            `<style>` such a drawing carries — when every rule in it is scoped to
            this drawing's root and does nothing but set this drawing's own
            colour properties.
    """
    violations: list[Violation] = []

    # The one font a drawing may carry: a standalone file's own subset of a
    # bundled hand or maths face, as `font_faces` writes it, and nothing else.
    if profile == "standalone":
        svg = FACE_STYLE.sub("", svg, count=1)

    # The rules are about markup. A label is text, and text may say `id="x"`,
    # `report.ttf` or `url(#a)` without being any of those, so what sits between
    # the tags of a text-bearing element is not searched. Nor is an item
    # attribute: its value is an author's id, which is data in the same way.
    svg = _TEXT_CONTENT.sub(r"\1", svg)
    svg = _ITEM_ATTRIBUTE.sub("", svg)
    # An item's link is the one reference out of the drawing allowed, and only
    # to where a document's `link` may point; its value is data from then on.
    for link in _LINK_ANCHOR.findall(svg):
        # Every character reference decoded, numeric ones included, as a browser
        # would: `java&#9;script:` is `javascript:` once the tab is dropped.
        refusal = link_refusal(html.unescape(link))
        if refusal:
            violations.append(Violation("safe-links", refusal))
    svg = _LINK_ANCHOR.sub("<a>", svg)

    identifiers = _ID_PATTERN.findall(svg)
    prefix = namespace
    if prefix is None and identifiers:
        prefix = identifiers[0].split("-")[0]

    declared = theme.declared_colours().union(*(other.declared_colours() for other in variants))
    # A chat's colours paint its own picture of a phone, not the page: allowed, but not
    # part of the palette a page is checked against.
    declared |= theme.chat.colours.union(*(other.chat.colours for other in variants))
    styles = _STYLE_ELEMENT.findall(svg)
    if "<style" in svg and not (
        len(styles) == 1
        and svg.count("<style") == 1
        and prefix is not None
        and _scoped_style(styles[0], prefix, declared)
    ):
        violations.append(
            Violation("no-style-element", "a <style> element leaks into the host page")
        )
    for style in _STYLE_ATTRIBUTE.findall(svg):
        if prefix is None or not _scoped_declarations(style, prefix):
            violations.append(
                Violation(
                    "no-style-element",
                    f"style={style!r} does more than read this diagram's own colours",
                )
            )

    font_reference = _FONT_REFERENCE_PATTERN.search(svg)
    if font_reference:
        violations.append(
            Violation(
                "no-embedded-font", f"references a font resource: {font_reference.group(0)!r}"
            )
        )
    if _REFERENCE.search(svg):
        violations.append(
            Violation(
                "no-external-reference",
                "an href other than an item's <a href> reaches outside this diagram",
            )
        )

    for identifier in identifiers:
        if prefix is None or not identifier.startswith(f"{prefix}-"):
            violations.append(
                Violation(
                    "namespaced-ids",
                    f"id {identifier!r} is not prefixed with the document namespace "
                    f"{prefix!r}, so it can collide with another diagram on the page",
                )
            )
    for reference in _URL_PATTERN.findall(svg):
        if prefix is None or not reference.startswith(f"{prefix}-"):
            violations.append(
                Violation("namespaced-ids", f"url(#{reference}) points outside this diagram")
            )

    for attribute, value in _PAINT_PATTERN.findall(svg):
        if value.startswith("url(#") or value in declared:
            continue
        violations.append(
            Violation(
                "declared-colours-only",
                f"{attribute}={value!r} is not a colour theme {theme.name!r} declares",
            )
        )

    if profile == "standalone" and "currentColor" in svg:
        violations.append(
            Violation(
                "standalone-resolves-colour",
                "currentColor has nothing to inherit from in a standalone file, so it "
                "would resolve to the converter's default ink",
            )
        )

    return tuple(violations)


def _scoped_style(css: str, prefix: str, declared: frozenset[str]) -> bool:
    """True when `css` only sets `--{prefix}-cN` properties on `#{prefix}-svg`.

    The grammar is closed on purpose — the root's own selector, the same under
    an ancestor's `data-theme`, or the same inside a `prefers-color-scheme`
    query — so a rule cannot reach anything outside the diagram, and every value
    it sets is a colour one of the themes declares.
    """
    root = re.escape(f"#{prefix}-svg")
    rule = re.compile(rf'(?:\[data-theme="[a-z][a-z0-9-]*"\] )?{root}\{{([^{{}}]*)\}}')
    media = re.compile(
        rf"@media \(prefers-color-scheme: (?:light|dark)\)\{{{root}\{{([^{{}}]*)\}}\}}"
    )
    position = 0
    while position < len(css):
        found = rule.match(css, position) or media.match(css, position)
        if found is None:
            return False
        for declaration in filter(None, found.group(1).split(";")):
            name, _, value = declaration.partition(":")
            if not re.fullmatch(rf"--{re.escape(prefix)}-c\d+", name):
                return False
            if value not in declared and not value.startswith(f"url(#{prefix}-"):
                return False
        position = found.end()
    return True


def _scoped_declarations(style: str, prefix: str) -> bool:
    """True when a `style` attribute only paints with this diagram's properties."""
    paint = rf"(?:fill|stroke):var\(--{re.escape(prefix)}-c\d+\)"
    return re.fullmatch(rf"{paint}(?:;{paint})*", style) is not None


__all__ = [
    "PRECISION",
    "PROFILES",
    "Violation",
    "check_embedding_safety",
    "emit",
    "format_number",
    "ink_inset",
    "namespace_for",
    "ordinal_patterns",
    "outline",
]
