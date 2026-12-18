# Proposal: `sketch`: a hand-drawn look for every kind

Status: **proposed**, waiting on the owner's decisions (end of this file). Owner request
(2026-12-18). Size **M**: no layout work; one pass in the emitter, one bundled font, one
theme table and the checks that keep them honest.

Pencil-and-pen drawings: lines that wobble and overshoot, shapes outlined twice, fills
shaded with loose parallel strokes, and a handwritten face. The look of
[rough.js](https://roughjs.com/) (which Excalidraw draws with) and
[chart.xkcd](https://timqian.com/chart.xkcd/), written in Python so it is the same in the
CLI, the PNG, the MCP server and the Pyodide playground.

## Is it worth it?

Yes. A sketched diagram says "this is a draft, argue with it", which is exactly what a
design document, a whiteboard handout or a teaching slide wants; Excalidraw's popularity
is mostly that. It costs every kind nothing: the look lives in the emitter and the theme,
not in any kind's code, so all 50 kinds get it at once and new kinds get it free.

## Mockups

Made with a throwaway prototype of the pass below (`/tmp`, not committed), over the
gallery's own reference documents, rendered to PNG with resvg.

- `sketch-1-before-after.png`: `flow-incident`, today and sketched (Caveat, roughness 1).
- `sketch-2-kinds.png`: sequence, chart, pie, mindmap, states, venn, entities, balloons.
- `sketch-3-fonts.png`: the four candidate faces on one flow.
- `sketch-4-roughness-fills.png`: roughness 0.5 / 1 / 2, and colour fills as hachure vs a
  flat wash.

## How it works

### Where: one pass at emit time

Every kind already ends as a `Scene` of five primitives (`Rect`, `Ellipse`, `Polygon`,
`Path`, text). The sketch pass sits in `emit._bare_element`: when the theme's `[sketch]`
is on, each non-text primitive is drawn as rough `<path>`s instead of its exact element,
with the same paint attributes. Consequences:

- **Layout is untouched.** Boxes, routes, clearance gaps and label positions are the
  ones the exact drawing has; only the ink moves, by at most a couple of units. The
  canvas does not clip it: `ink_inset` grows by the largest displacement the settings
  allow (endpoint jitter plus bowing, both capped by `roughness`), on top of the half
  stroke it already reserves.
- **Text is never wobbled.** It only changes face (below). Text stays `<text>`, so it is
  still selectable, searchable and read by screen readers.
- **Everything else carries over:** `--items` `data-ds-*` attributes and item `link`s go
  on the `<g>` that replaces the element; `--variant` dark mode, `currentColor`, the
  `inline` / `standalone` profiles and the embedding-safety check are unchanged.
- **Variants share the sketch.** `--variant` requires every variant to draw the same
  geometry, differing only in paint (`variants.merged`). So `[sketch]` and the font stack
  are the drawing's, not the variant's: a variant inherits the base theme's `[sketch]`
  and `[font]`, and a variant theme that sets different ones is refused with that reason.
  The bundled `sketch` theme gets a `sketch-dark` companion for `--variant dark=…`.
- **The text output format is unaffected.**

### The strokes

For each segment, as rough.js does: a cubic Bézier from a jittered start to a jittered
end, its two control points pulled sideways by a *bowing* proportional to the segment's
length, drawn **twice** with different jitter. Ellipses and rounded corners are a
Catmull-Rom curve through jittered points that overshoots its start, like a pen closing a
loop. Straight polylines stay a chain of bowed segments, so an orthogonal route still
reads as orthogonal.

### Lighter where it matters

| What | Treatment | Why |
|---|---|---|
| Node outlines, frames, axes | full roughness, two passes | the look |
| Edge shafts, balloon and chat tails | half roughness, two passes | a route must still be followable |
| Arrow heads and other markers | one pass, ±0.4 units, filled | a head must stay a head |
| Dashed strokes | one pass, dash kept | two passes put the dashes out of step |
| Container washes (`fill_opacity` < 1) | flat, jittered outline, no hachure | hatching a group box buries what is in it (seen in the mockup of `states`) |
| Text | face only | legibility |

### Fills

A solid fill becomes **hachure**: parallel strokes at about −41°, clipped to the shape,
each lightly roughened. The four pattern fills (`dots`, `hatch`, `grid`, `cross`) stay as
they are, because they are what tells marks apart in greyscale. Since the `hatch` pattern
is also lines, the theme loader checks that a sketched `solid` and `hatch` differ in
direction, so the greyscale invariant (`docs/theme.md`) still holds. `fill = "wash"` keeps
solids flat instead (bottom-left of `sketch-4`).

### Determinism

The wobble must be identical run to run, machine to machine, CLI to Pyodide, or golden
tests and diffs break. Each primitive gets its own `random.Random`, seeded with a SHA-256
of the primitive's `repr` (geometry and role) XOR the theme's `seed`. Seeding per
primitive, not per drawing, means adding a node does not reshuffle every other wobble, so
a diff of a sketched SVG stays as small as the change. Coordinates go through the usual
3-decimal rounding. The prototype rendered byte-identical SVG on repeat runs.

### The font

The theme's `[font] sans` and `serif` lead with a bundled handwritten face, so text is
**measured** in that face and boxes fit it. `mono` stays DejaVu Sans Mono: code, ids and
entity columns must stay exact (see `entities-orders` in `sketch-2`). Candidates, all SIL
OFL 1.1, from the `@fontsource` npm packages (the registry already used for the emoji font),
Latin subset:

| Face | Weights | Size (Latin) | Notes |
|---|---|---|---|
| **Kalam** | 400, 700 | 29 kB each | upright, legible at 11 pt, a real bold — recommended |
| Patrick Hand | 400 | 30 kB | very legible, condensed; bold would be synthetic |
| Architects Daughter | 400 | 22 kB | the most "whiteboard"; wide, bold synthetic |
| Caveat | 400, 700 | 117 kB | the most handwritten, but small on the em: needs a ~1.25× type scale |

None covers `→` or `✓`; the existing fallback measures uncovered characters against the
bundled DejaVu, as it does today for any theme.

### Where a page has no such font

The PNG always matches (the font is bundled and passed to resvg). An SVG on a web page
uses the page's fonts, and a reader without Kalam gets the stack's next entry
(`cursive`), which is measured differently, so a tight label can overflow. Two ways out,
a decision for the owner (Q2):

1. **Standalone SVG embeds the face.** `--profile standalone` adds a subset `@font-face`
   (only the glyphs used, ~10–20 kB as a data URI). Inline SVG stays font-free, and the
   docs, the MkDocs/Sphinx plugins and the playground load the face for the page. Needs
   `check_embedding_safety` to allow exactly that one rule in `standalone`.
2. **Never embed.** Documented: load the font yourself, or use PNG.

### Settings

A `[sketch]` table in the theme, so it is data like everything else and any theme can be
sketched:

```toml
[sketch]
on = true
roughness = 1.0     # 0.25–3; 0.5 is "neat hand", 2 is "on the train"
bowing = 1.0        # how far long lines sag
passes = 2          # 1 for a single pen line
fill = "hachure"    # or "wash"
hachure_gap = 5.5   # user units between fill strokes
seed = 0            # change it for another drawing of the same thing
```

…plus a bundled **`sketch` theme** (default + `[sketch] on` + the hand face), so the
common case is `"theme": "sketch"` in a document, `--theme sketch`, or the playground's
theme menu. Whether to also allow sketching *another* theme (accent, blueprint) from the
document is Q1.

## Cost and risks

- **SVG size:** about 3.5× (`flow-incident`: 3.5 kB → 12.2 kB). Fine for docs; noted in
  `docs/format.md`.
- **Busy kinds** (dense `sequence`, `pie` slices meeting at the centre) look heavier,
  because shared edges are drawn by both neighbours. A light fix is in scope: a stroke
  shorter than 2 units is drawn once, and a `Path` that exactly retraces another is skipped.
- **Pyodide:** pure Python, `random` and `hashlib` only; same output, no new dependency.
- **The playground** needs the face as a webfont (one woff2, ~25 kB) to display it.

## Refused, and why

- **Wobbling text** (per-glyph jitter): illegible and breaks measurement.
- **Random seeds** (time-based): breaks diffs and tests. A different look is `seed = n`.
- **Sketch per node or per edge**: the look is the drawing's, not a role's; mixing exact
  and sketched ink in one figure reads as a rendering bug.
- **A JS dependency on rough.js**: the CLI and PNG need it in Python anyway.

## Later, not in this proposal

- More fill styles from rough.js: `zigzag`, `cross-hatch`, `dots` drawn by hand.
- A second, more "marker" face, or a pencil texture (an SVG filter) for PNG only.

## Decisions for the owner

1. **How is it switched on?** (a) bundled `sketch` theme only; (b) also a document field
   `"sketch": true` (and CLI `--sketch`) that sketches whatever theme is in use, e.g.
   accent or blueprint. Recommended: **(b)**, it is the same `[sketch]` table either way.
2. **Fonts in SVG:** embed a subset in `standalone` SVG (option 1 above), or never embed.
   Recommended: **embed in standalone only**.
3. **Which face?** Kalam (recommended), Patrick Hand, Architects Daughter or Caveat
   (`sketch-3-fonts.png`).
4. **Default roughness:** 0.5, **1** (recommended), or 2 (`sketch-4`).
5. **Solid fills:** hachure by default (recommended) or flat wash.
