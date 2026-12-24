"""The public entry point: a document and a theme in, an SVG string out.

drawspec is a pure function, and this is it. The order of operations is the whole
design in one place:

1. **Parse** the document, rejecting every field the author must not control.
2. **Load** the theme, rejecting any pair of roles a greyscale reader could not
   tell apart.
3. **Fit**: find the largest factor in the theme's band at which the content fits,
   applying it to all four type levels together, and raise `FitError` if there is
   none rather than shrinking past the band or letting text overflow.
4. **Render** to a `Scene` with whichever family the kind selects.
5. **Frame**: centre the drawing on the canvas and give it the theme's outer
   margin on all four sides — the two things about a figure's edge that must be
   the same for every kind, and were not while each family decided its own.
6. **Clear**: break every stroke that would be drawn through a word, which is the
   one defect a family cannot see because it only knows its own primitives.
   In the `standalone` profile, a theme with a sheet (`[canvas] border`, …)
   then moves the drawing clear of its border and title block — see
   `drawspec.sheet`.
7. **Emit**, which is the only place styling happens and therefore the only place
   embedding safety is enforced.

Every failure has its own type and is raised as early as it can be detected, so
an author working blind gets the most specific message available rather than a
downstream symptom.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Final

from drawspec.clearance import cleared
from drawspec.emit import check_embedding_safety, emit, namespace_for
from drawspec.errors import DrawspecError, EmitError, FitError, ThemeError
from drawspec.geometry import Fitted, fit
from drawspec.kinds import TEXT_KINDS, scene_for, text_for
from drawspec.scene import Scene, moved
from drawspec.schema import FILES_KINDS, Document, Sketch, parse_document
from drawspec.sheet import Sheet, around
from drawspec.text.measure import TextMeasurer
from drawspec.textgrid import CHARSETS, default_width
from drawspec.theme import MAX_SEED, SketchConfig, Theme, hand_drawn, load_theme
from drawspec.variants import BASE_NAME, check_names, merged


def render(
    document: Mapping[str, Any],
    theme: Theme | str | Path | None = None,
    profile: str = "inline",
    *,
    variants: Mapping[str, Theme | str | Path] | None = None,
    items: bool = False,
) -> str:
    """Render a document mapping to SVG.

    Args:
        document: the document, as parsed from JSON or built in Python.
        theme: a `Theme`, a bundled theme name, a theme file path, or None for the
            default. A `theme` named by the document is used when this is None.
        profile: `inline` (default) or `standalone` — see `drawspec.emit`.
        variants: more themes for the same drawing, by the name a page selects
            each with (`data-theme="dark"`). The SVG then carries every theme's
            colours as CSS custom properties and switches between them — see
            `drawspec.variants`. A variant named `dark` also follows the reader's
            `prefers-color-scheme`. `theme` is the base and answers to `light`.
        items: write `data-ds-item` (and an edge's `data-ds-from`/`data-ds-to`) on
            each element drawn for a node or edge, for a script to highlight. Off
            by default; the drawing is the same either way.

    A sketched drawing (`[sketch] on`, or the document's `sketch`) draws a fresh
    seed unless the document gives one; see `sketch_config`.

    Raises:
        DocumentError: the document violates the schema, with the offending
            field's JSON pointer.
        ThemeError: the theme is malformed or greyscale-ambiguous, or a variant
            draws the document differently from the base in more than colour.
        FitError: the content cannot fit at the theme's minimum legible size.
        EmitError: a primitive names a role the theme does not declare, or the
            SVG failed its own embedding-safety check.
    """
    return render_document(parse_document(document), theme, profile, variants=variants, items=items)


def render_document(
    document: Document,
    theme: Theme | str | Path | None = None,
    profile: str = "inline",
    *,
    variants: Mapping[str, Theme | str | Path] | None = None,
    items: bool = False,
) -> str:
    """Render an already-parsed `Document`. See `render`."""
    if variants:
        check_names(list(variants))
    placed, sheet = _drawn(document, theme, profile)
    drawing, fitted = placed.value, placed.theme
    links = dict(document.links)
    sketch = sketch_config(fitted, document)
    if not variants:
        return emit(drawing, fitted, profile, sheet=sheet, items=items, links=links, sketch=sketch)

    # Every theme is drawn under the base's namespace and with patterns named by
    # use, so the drawings can differ only in paint — which `merged` checks.
    namespace = namespace_for(drawing, fitted, profile, sheet)
    drawings = [
        (
            BASE_NAME,
            fitted,
            emit(
                drawing,
                fitted,
                profile,
                namespace=namespace,
                sheet=sheet,
                ordinal=True,
                items=items,
                links=links,
                sketch=sketch,
            ),
        )
    ]
    for name, source in variants.items():
        other_placed, other_sheet = _drawn(document, source, profile)
        other, other_theme = other_placed.value, other_placed.theme
        if other_theme.sketch != fitted.sketch or other_theme.font != fitted.font:
            raise ThemeError(
                f"variant {name!r}: its [sketch] or [font] differs from the base theme's. "
                f"Variants differ only in colour; a sketch and its faces are the drawing's."
            )
        svg = emit(
            other,
            other_theme,
            profile,
            namespace=namespace,
            sheet=other_sheet,
            ordinal=True,
            items=items,
            links=links,
            sketch=sketch,
        )
        drawings.append((name, other_theme, svg))
    svg = merged(drawings, namespace)
    violations = check_embedding_safety(
        svg, fitted, profile, namespace=namespace, variants=[t for _, t, _ in drawings[1:]]
    )
    if violations:
        raise EmitError(
            "the multi-theme SVG failed its own embedding-safety check: "
            + "; ".join(str(violation) for violation in violations)
        )
    return svg


def scene_document(document: Document, theme: Theme | str | Path | None = None) -> Fitted[Scene]:
    """The drawing as pieces instead of SVG, for a tool that draws or animates it itself.

    `value` is the scene `render_document` emits inline: every primitive in final
    coordinates, with its role and the `item` it was drawn for. `theme` is the one it
    fitted at, whose type scale gives each text run its size and which
    `drawspec.emit.outline` needs. A hand-drawn document comes as its clean geometry:
    the pen is the emitter's.
    """
    return _drawn(document, theme, "inline")[0]


def with_sketch(document: Document, on: bool | None = None, seed: int | None = None) -> Document:
    """`document` with a caller's `--sketch` and `--seed` over its own `sketch`.

    The caller's word wins: it is applied to the document, which wins over the
    theme. None leaves each as the document has it.
    """
    if on is None and seed is None:
        return document
    current = document.sketch or Sketch(on=None)
    return replace(
        document,
        sketch=replace(
            current,
            on=current.on if on is None else on,
            seed=current.seed if seed is None else seed,
        ),
    )


#: The seed wherever output is committed or compared: `drawspec build`, the
#: GitHub Action, pre-commit, the Markdown, MkDocs, Sphinx and pandoc plugins, and
#: the gallery. A rebuild must not rewrite every sketched SVG.
PINNED_SEED: Final = 0


def pinned(document: Document) -> Document:
    """`document` with its sketch seed pinned to `PINNED_SEED` unless it names one."""
    if document.sketch is not None and document.sketch.seed is not None:
        return document
    return with_sketch(document, None, PINNED_SEED)


def sketched(theme: Theme, document: Document) -> Theme:
    """`theme`, sketched or not as the document's `sketch` says.

    A sketched theme is also set in the hand faces, one type step up (see
    `hand_drawn`), before anything is measured, so boxes fit the handwriting.
    """
    on = document.sketch.on if document.sketch is not None else None
    if on is not None and on != theme.sketch.on:
        theme = replace(theme, sketch=replace(theme.sketch, on=on))
    return hand_drawn(theme) if theme.sketch.on else theme


def sketch_config(theme: Theme, document: Document) -> SketchConfig | None:
    """What this render sketches with, or None when it is not sketched.

    The seed is the document's (or `--seed`'s, which the CLI writes there), else a
    fresh one: two renders of one document are two drawings of it. The seed used
    is written on the SVG root, so a drawing can be reproduced.
    """
    if not theme.sketch.on:
        return None
    seed = document.sketch.seed if document.sketch is not None else None
    return SketchConfig(theme.sketch, secrets.randbelow(MAX_SEED + 1) if seed is None else seed)


def _drawn(
    document: Document, theme: Theme | str | Path | None, profile: str
) -> tuple[Fitted[Scene], Sheet | None]:
    """The finished drawing with the theme it fitted at, and its sheet, if any."""
    resolved = sketched(
        load_theme(theme if theme is not None else (document.theme or None)), document
    )
    if document.width:
        # The document may override the canvas width and nothing else: width is
        # binding, because a build renders one document at several widths. It is
        # put on the theme here and read from there by everything downstream, so
        # a family never has to ask which of the two won — and so the margin
        # below comes out of whichever width that was.
        resolved = replace(resolved, canvas=replace(resolved.canvas, width=document.width))

    measurer = TextMeasurer(resolved.font.stacks())
    fitted = fit(
        resolved,
        lambda scaled: _within_height(
            _within_width(scene_for(document, scaled, measurer), scaled), document
        ),
    )
    placed = framed(_placed(fitted.value, fitted.theme, document), fitted.theme)
    drawing = cleared(placed, fitted.theme, measurer)
    if profile == "standalone" and fitted.theme.canvas.sheet:
        # The sheet is the standalone canvas's furniture; inline, the page is
        # the canvas and the theme's sheet is ignored like its `ink` is.
        drawing, sheet = around(drawing, fitted.theme, document, measurer)
        return replace(fitted, value=drawing), sheet
    return replace(fitted, value=drawing), None


def _placed(scene: Scene, theme: Theme, document: Document) -> Scene:
    """`centred`, except for a `files` tree the theme puts at the left.

    A listing reads from its left edge the way the text around it does, so a
    tree centred in a wide canvas starts halfway across the column. It keeps the
    canvas width either way — only where the drawing sits on it changes.
    """
    left = document.kind in FILES_KINDS and theme.files.align == "left"
    if left and theme.canvas.width_mode == "fixed" and scene.width < theme.canvas.width:
        return _shifted(scene, 0.0, theme.canvas.width)
    return centred(scene, theme)


def render_text(document: Document, *, width: int | None = None, charset: str = "unicode") -> str:
    """A document as plain text, for a code block, a terminal or a commit message.

    A second emitter rather than a rasteriser: each kind with a text form lays
    itself out on a character grid from its layout's topology — rows, columns,
    order, intervals — and never from the SVG's coordinates, which are in points
    with proportional type and would collide when rounded to cells.

    `width` is in terminal cells (an East Asian wide character is two); left
    out, it is 80, or 100 for `lanes` and `sequence`, whose parties sit side by
    side. The caller's width always wins. A drawing
    that does not fit is refused at the pointer of its widest thing, with the
    width it needs; nothing is wrapped mid-word or truncated. `charset` is
    `unicode` (box drawing) or `ascii` (bytes below 128 only). A `files` tree
    with `style: "ascii"` is drawn in ASCII whatever `charset` says, as it always
    was.

    Raises:
        DrawspecError: the kind has no text form, or a label has a character
            with no ASCII spelling in an `ascii` drawing.
        FitError: the drawing is wider than `width`.
    """
    if charset not in CHARSETS:
        raise DrawspecError(f"charset must be one of {', '.join(CHARSETS)}; got {charset!r}")
    if document.kind not in TEXT_KINDS:
        raise DrawspecError(
            f"a {document.kind!r} document has no text form. The kinds that have one are "
            f"{', '.join(f'`{kind}`' for kind in TEXT_KINDS)}. Render it as SVG."
        )
    if document.links:
        document = _words_with_links(document)
    return text_for(document, default_width(document.kind) if width is None else width, charset)


def _words_with_links(document: Document) -> Document:
    """`document` with each item's `link` written after its words, `<like this>`.

    The text form has no `<a>`, so the address is part of what is read. A
    `mindmap` and `entities` have no text form, so only nodes, edges,
    participants and messages carry one here.
    """
    links = dict(document.links)

    def after(words: str, key: str) -> str:
        link = links.get(key)
        return words if link is None else f"{words} <{link}>".lstrip()

    return replace(
        document,
        nodes=tuple(replace(n, text=after(n.text, f"node:{n.id}")) for n in document.nodes),
        edges=tuple(
            replace(e, label=after(e.label, f"edge:{i}")) for i, e in enumerate(document.edges)
        ),
        participants=tuple(
            replace(p, text=after(p.text, f"node:{p.id}")) for p in document.participants
        ),
        messages=tuple(
            replace(m, text=after(m.text, f"edge:{i}")) for i, m in enumerate(document.messages)
        ),
        pert_activities=tuple(
            replace(a, text=after(a.text or a.id, f"node:{a.id}")) for a in document.pert_activities
        ),
        automaton_states=tuple(
            replace(s, text=after(s.text or s.id, f"node:{s.id}"))
            for s in document.automaton_states
        ),
        networks=tuple(
            replace(n, text=after(n.text or n.id, f"node:{n.id}")) for n in document.networks
        ),
        hosts=tuple(replace(h, text=after(h.text or h.id, f"node:{h.id}")) for h in document.hosts),
        items=tuple(
            replace(item, text=after(item.text, f"item:{item.id or index}"))
            for index, item in enumerate(document.items)
        ),
        tasks=tuple(replace(t, text=after(t.text, f"task:{t.id}")) for t in document.tasks),
        cards=tuple(
            replace(card, text=after(card.text, f"card:{index}"))
            for index, card in enumerate(document.cards)
        ),
        rag_rows=tuple(
            replace(row, text=after(row.text, f"row:{index}"))
            for index, row in enumerate(document.rag_rows)
        ),
        meters=tuple(
            replace(meter, text=after(meter.text, f"meter:{index}"))
            for index, meter in enumerate(document.meters)
        ),
        packet_fields=tuple(
            replace(field, text=after(field.text, f"field:{index}"))
            for index, field in enumerate(document.packet_fields)
        ),
        railroad_rules=tuple(
            replace(rule, name=after(rule.name, f"rule:{rule.name}"))
            for rule in document.railroad_rules
        ),
    )


#: How far over the canvas a drawing may measure before it is refused, in user
#: units. Not a tolerance for overflow — a hundredth of a unit is a rounding
#: difference between two ways of adding up the same layout, and is a tenth of a
#: rendered pixel at any size these are read at.
_WIDTH_EPSILON: Final = 0.01


def _within_width(scene: Scene, theme: Theme) -> Scene:
    """`scene`, or a `FitError` when it is wider than the canvas it must share.

    A family checks its **layout** against the width — `max_width` on the graph
    engine, an equal share per column, a plot area — but the drawing is not the
    layout. A back edge routed around the outside, an edge label placed left of
    the leftmost box, a band's bar and name beside the chain: all of these are
    measured *after* placement and none of them is in any family's budget. So a
    layout that exactly fills the width produces a drawing that does not fit in
    it, and `centred` leaves a scene already at or over the canvas alone — by
    design, since its whole job is to add margin rather than remove it. The
    oversized scene goes straight out as an oversized `viewBox`.

    That breaks the one property this project checks across kinds rather than
    within one: `canvas_width_variance == 0`. A figure 90 units wider than its
    neighbours is read at a different type size on the same page, which is the
    corpus's most repeated complaint arriving by the back door.

    Checked here, once, for every kind — the same argument `_within_height`
    makes, and the same lever: raising `FitError` inside the fit loop makes the
    elastic fit try a smaller type scale first and only then refuse. A family
    doing its own checking would have to reimplement that, and the two that
    produce ink outside their own placements would have had to agree.

    `width_mode = "ink"` is exempt, because a drawing sized on its own has no
    canvas to overflow — that is what the setting means.
    """
    if theme.canvas.width_mode != "fixed":
        return scene
    if scene.width > theme.canvas.width + _WIDTH_EPSILON:
        raise FitError(
            f"this drawing measures {scene.width:.0f} units across and the canvas is "
            f"{theme.canvas.width:.0f}. What is over the edge is drawn beside the boxes "
            f"rather than by them — a label, a back edge, a band's name — so it is not in "
            f"the layout's own budget. Shorten the longest label, split the diagram, or "
            f"give it more width."
        )
    return scene


def framed(scene: Scene, theme: Theme) -> Scene:
    """`scene` in its channel of blank: the theme's outer margin, on all four sides.

    The one place a drawing is given that channel. Every family used to decide it
    for itself and they disagreed — 24 units for a flow chart, 10 for a cycle,
    none at all for a stack — which is invisible in any one diagram and obvious
    the moment two of them share a page: a timeline above a flow chart bled to the
    edge beside a quarter-inch of white.

    It goes **around** `[canvas] width` rather than being taken out of it, and
    that is the whole of the difference between the two ways to do this. Taken
    out, every drawing loses the margin from its layout budget: the families that
    deliberately span the canvas would each need to know about it, and a timeline
    already within ten units of the width its own tick spacing demands stops
    fitting — a document that used to draw would refuse, because the theme grew a
    frame. Added around, `width` keeps meaning the width of the *drawing*,
    `height` and `height_binding` keep meaning the height of the drawing, no
    layout budget moves, and the emitted canvas is `width + margin * 2` for every
    kind alike. Two diagrams on one page are still one width, which is the
    property `width` exists for.

    Applied after `centred`, because centring is what makes the drawing the
    canvas's width; framing before it would hand `centred` a scene already wider
    than the canvas and it would decline to centre anything.
    """
    margin = theme.canvas.margin
    if not margin:
        return scene
    return replace(
        scene,
        width=scene.width + margin * 2,
        height=scene.height + margin * 2,
        primitives=tuple(moved(primitive, margin, margin) for primitive in scene.primitives),
    )


def _within_height(scene: Scene, document: Document) -> Scene:
    """`scene`, or a `FitError` when a binding height is not met.

    This is what makes `height_binding` bind. The field was parsed, documented as
    "makes height a constraint rather than a hint", and then read by nothing at
    all: a four-node flow asking for `height: 80` came back 340 units tall, exit
    0, no refusal — the third outcome the format page promises never to produce.

    It is enforced here rather than in each family because the answer is the same
    for all of them, and because *here* is where the lever already exists: raising
    `FitError` inside the fit loop makes the elastic fit try a smaller type scale
    and then refuse, which is what a constraint on a rendered size means. A family
    doing its own checking would have to reimplement that, and six of the kinds
    would have forgotten to.

    `height` on its own stays advisory, which is what it says. Only the chart
    kinds read it as a plot height, and none of them treated it as a ceiling.

    **It bounds the drawing, not the emitted canvas** — the file comes out
    `margin * 2` taller, the same way a `width` of 640 comes out a 664-wide file.
    That is deliberate and it is what keeps the two fields meaning the same kind
    of thing: `[canvas] margin` frames the drawing from outside, so both `width`
    and `height` describe what is inside the frame. Bounding the canvas here
    instead would make a binding height quietly shrink whenever a theme widened
    its margin, which is the coupling the frame was moved out of the families to
    remove.
    """
    if not document.height_binding or not document.height:
        return scene
    if scene.height > document.height:
        raise FitError(
            f"this drawing is {scene.height:.0f} units tall and `height_binding` asks "
            f"for {document.height:.0f}. Give it more height, drop `height_binding` to "
            f"make the height advisory again, or restructure the diagram — usually "
            f"fewer ranks, or a wider canvas so each rank holds more."
        )
    return scene


def centred(scene: Scene, theme: Theme) -> Scene:
    """`scene` on the theme's canvas, its drawing centred — the last step before SVG.

    One line of the pipeline, and it is what makes the theme's single canvas
    width mean anything. A family produces a drawing as wide as it needed to be;
    this puts that drawing on the canvas every other diagram is also on, so two
    diagrams in one document are read at one type size instead of at whatever
    each one's own width happens to scale to. See `Canvas.width_mode`.

    Done here rather than in each family for the usual reason: a family that
    forgot would be wrong in a way only a reader with two diagrams open could
    see. A drawing already at or over the canvas width is returned untouched, so
    this can only ever add margin.
    """
    if theme.canvas.width_mode != "fixed" or scene.width >= theme.canvas.width:
        return scene
    return _shifted(scene, (theme.canvas.width - scene.width) / 2, theme.canvas.width)


def _shifted(scene: Scene, offset: float, width: float) -> Scene:
    """Every primitive moved right by `offset`, on a canvas `width` wide."""
    return replace(
        scene,
        width=width,
        primitives=tuple(moved(primitive, offset, 0.0) for primitive in scene.primitives),
    )


def render_file(
    path: str | Path,
    theme: Theme | str | Path | None = None,
    profile: str = "inline",
) -> str:
    """Read a JSON document from `path` and render it. See `render`."""
    from drawspec.schema import load_document

    return render_document(load_document(path), theme, profile)


__all__ = [
    "centred",
    "framed",
    "render",
    "render_document",
    "render_file",
    "render_text",
    "scene_document",
]
