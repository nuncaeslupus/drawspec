# Proposal: `sketch`: a hand-drawn look for every kind

Status: **proposed**, round 2 after the owner's first feedback (2026-12-18: font too
small and hard to read; wanted rough lines, not double lines; fills a little out of the
lines; some randomness, with a known seed for tests). Owner request (2026-12-18). Size **M**: no layout work; one pass in the emitter, one bundled font, one
theme table and the checks that keep them honest.

Pen-and-pencil drawings: one rough line per stroke that wobbles and overshoots its
corners, fills laid down a little off the lines, and a legible handwritten face. Close to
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
gallery's own reference documents, rendered to PNG with resvg. Round 2:

- `round2-1-lines.png`: `flow-incident` today; rough line; ink line (pen pressure);
  roughness 2.
- `round2-2-fills.png`: colour and pattern fills off the lines, hachure, bars, venn.
- `round2-3-fonts.png`: six faces at a 13 pt body (today's is 11 pt).
- `round2-4-kinds.png`: sequence, mindmap, states, entities.
- `round2-5-seeds.png`: one document, three seeds.

Round 1 (`sketch-1…4`, double strokes and Caveat) was turned down.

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

**One line per stroke**, not two. Each segment is resampled every ~9 units and pushed
sideways by smooth noise (two low-frequency sines with random phase) plus a slow sag
along its whole length, then drawn as one Catmull-Rom curve. Each end over- or
undershoots by a unit or two, so box corners cross the way a pen's do. An edge route is
one continuous line through its corners; a circle or a pill is one loop with radial
noise that runs a little past its start.

Two line styles (`line`):

- **`rough`** (default): a constant-width stroke, as above.
- **`ink`**: the same centre line drawn as a filled outline whose width swells and thins
  along it, like pen pressure. Dashed strokes stay `rough`, because a dash pattern needs
  a stroke.

### Lighter where it matters

| What | Treatment | Why |
|---|---|---|
| Node outlines, frames, axes | full roughness | the look |
| Edge shafts, balloon and chat tails | 0.6× roughness | a route must still be followable |
| Arrow heads and other markers | ±0.4 units, filled | a head must stay a head |
| Dashed strokes | `rough` line, dash kept | a dash pattern needs a stroke |
| Container washes (`fill_opacity` < 1) | off-register at 0.4×, never hachure | hatching a group box buries what is in it |
| Text | face only | legibility |

### Fills

**Off the lines.** A fill is laid down as its own shape: the outline resampled, shifted by
2–3.5 units in a random direction and given its own slow wobble, so colour and patterns
spill past the line on one side and stop short of it on the other, as when you colour in
by hand. This applies to solid colours and to the pattern fills (`dots`, `hatch`, `grid`,
`cross`) alike. Pattern fills keep their patterns, because they are what tells marks apart
in greyscale.

`fill` chooses what a **solid** becomes:

- **`offset`** (default): the flat colour, off the lines (top-left of `round2-2`).
- **`hachure`**: loose parallel strokes at about −41°, each running past the outline at
  both ends (top-right of `round2-2`). Since the `hatch` pattern is also lines, the theme
  loader checks the two differ in direction, so the greyscale invariant
  (`docs/theme.md`) still holds.

### Randomness and seeds

**Random by default**: each render draws a fresh seed, so two renders of one document
are two drawings of it (`round2-5`). A **seed** fixes it: `"seed": 7` in the document's
sketch options or `--seed 7`, and the same seed gives byte-identical SVG on every machine,
in the CLI and in Pyodide (`random.Random` and SHA-256 only, no `hash()`). Each primitive
gets its own generator, seeded from the drawing's seed and a SHA-256 of the primitive
(geometry and role), so with a fixed seed adding a node does not reshuffle every other
wobble, and the diff stays as small as the change.

Where output is **committed or compared**, a seed is pinned, so nothing churns:

- tests and golden files (seed 0);
- `drawspec build`, the GitHub Action, pre-commit, MkDocs and Sphinx: seed 0 unless
  the document sets one, so a rebuild does not rewrite every sketched SVG;
- the gallery.

The CLI, the playground and the MCP server use a fresh seed when none is given, and
report the seed used (a `data-ds-seed` attribute on the SVG root), so a drawing you like
can be reproduced.

### The font

The theme's `[font] sans` and `serif` lead with a bundled handwritten face, so text is
**measured** in that face and boxes fit it. The sketch theme also raises the type scale
one step (body 11 → 13 pt, labels 10 → 12, headings 13 → 15, title 15 → 17), because
handwriting reads smaller than DejaVu at the same size. `mono` stays DejaVu Sans Mono:
code, ids and entity columns must stay exact (`entities-orders` in `round2-4`).
Candidates, all SIL OFL 1.1, from the `@fontsource` npm packages (already used for the
emoji font), Latin subset:

| Face | Weights | Size (Latin) | Notes |
|---|---|---|---|
| **Shantell Sans** | 400, 700 | 211 kB, 191 kB | the most legible; open, upright, handwritten without being cute; recommended. The size is its contextual alternates: subsetting to the glyphs drawspec covers and dropping the bouncy `calt` should cut it a lot (not yet measured) |
| Kalam | 400, 700 | 29 kB each | handwritten and fairly legible, but slanted |
| Comic Neue | 400, 700 | 28 kB, 27 kB | very legible, reads as "comic" more than "hand" |
| Patrick Hand | 400 | 30 kB | condensed, small at a given size; bold would be synthetic |
| Gaegu | 400, 700 | 21 kB, 20 kB | light and wide-spaced; faint at small sizes |
| Architects Daughter | 400 | 22 kB | the most "whiteboard"; bold synthetic |

Caveat (round 1) is dropped: too small and hard to read. None covers `→` or `✓`; the
existing fallback measures uncovered characters against the bundled DejaVu, as it does
today for any theme.

### Where a page has no such font

The PNG always matches (the font is bundled and passed to resvg). An SVG on a web page
uses the page's fonts, and a reader without the face gets the stack's next entry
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
line = "rough"      # or "ink" (pen pressure)
fill = "offset"     # solids off the lines; or "hachure"
offset = 1.0        # how far fills miss the lines, 0 to colour inside them
hachure_gap = 5.0   # user units between fill strokes
# seed: none here. A fresh one per render; pin it with --seed or the document.
```

…plus a bundled **`sketch` theme** (default + `[sketch] on` + the hand face), so the
common case is `"theme": "sketch"` in a document, `--theme sketch`, or the playground's
theme menu. Whether to also allow sketching *another* theme (accent, blueprint) from the
document is Q1.

## Cost and risks

- **SVG size:** about 3–4× (round 1 measured `flow-incident` at 3.5 kB → 12.2 kB; the
  single line samples more points but draws once). Fine for docs; noted in
  `docs/format.md`.
- **Shared edges** (pie slices meeting at the centre, adjacent bars) are drawn by both
  neighbours, so they look heavier. In scope: a `Path` that exactly retraces another is
  skipped.
- **Unseeded output is not reproducible.** That is the point, but a bug report needs
  the seed: hence `data-ds-seed` on the root.
- **Pyodide:** pure Python, `random` and `hashlib` only; same output, no new dependency.
- **The playground** needs the face as a webfont (one woff2, ~25 kB) to display it.

## Refused, and why

- **Wobbling text** (per-glyph jitter): illegible and breaks measurement.
- **Double strokes** (round 1): the owner wants one rough line.
- **Sketch per node or per edge**: the look is the drawing's, not a role's; mixing exact
  and sketched ink in one figure reads as a rendering bug.
- **A JS dependency on rough.js**: the CLI and PNG need it in Python anyway.

## Later, not in this proposal

- More fill styles from rough.js: `zigzag`, `cross-hatch`, `dots` drawn by hand.
- Pencil (grey, grainy) as a third `line`, via an SVG filter in PNG only.
- A second, more "marker" face, or a pencil texture (an SVG filter) for PNG only.

## Decisions for the owner

Settled in round 2 from the owner's feedback: one rough line, not two; fills off the
lines; random by default with a seed for tests and committed output; bigger type.

1. **Line style default:** `rough` (recommended) or `ink` (`round2-1`, bottom-left).
2. **Which face?** Shantell Sans (recommended), Kalam, Comic Neue or another from
   `round2-3`.
3. **Default roughness:** 1 or 2 (`round2-1`). Recommended: **1.5**, between the two.
4. **Solid fills:** `offset` colour (recommended) or `hachure` (`round2-2`).
5. **How is it switched on?** Bundled `sketch` theme only, or also `"sketch": true` on
   top of any theme (accent, blueprint). Recommended: **both**.
6. **Fonts in SVG:** embed a subset in `standalone` SVG only (recommended), or never.
