# Proposal: `sketch`: a hand-drawn look for every kind

Status: **approved** (2026-12-18, round 11): every decision taken (end of this file).
Owner request (2026-12-18), shaped over eleven
rounds of mockups the same day. Size **M**: no layout work; one pass in the emitter, two
bundled fonts, one theme table and the checks that keep them honest.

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
gallery's own reference documents, rendered to PNG with resvg. Round 11:
`round11-1-bold-dots.png` and `round11-2-bold.png` (bold strokes re-passed less, so they
never get too thick; small circles drawn lopsided, like a quick hand circle).
Round 10:
`round10-1-repass.png` (re-passes a bit wider; the pie's rim gets them too),
`round10-2-kinds.png` (gantt, board, journey, sequence, lanes, states),
`round10-3-styles.png` (today vs sketch over the brand, blueprint and accent themes).
Round 9:
`round9-1-repass.png` (re-passes read as a wider line), `round9-2-paint.png` (paint spills
as much as it misses; no spikes at sharp corners), `round9-3-mindmap.png` (the sketch
theme's lighter mindmap taper). Round 8:
`round8-1-repass.png` (re-passes a little harder) and `round8-2-paint.png` (paint under
the lines, long stretches over or short of them). Round 7: `round7-1…2`.

Round 6:

- `round6-1-repass.png`: re-passes more often and longer, never on short strokes.
- `round6-2-paint.png`: `paint` fills (one flat coat, ragged edge) on pie, bars, venn;
  pie with hachure, whose pattern fills get the same ragged edge.

Round 5:

- `round5-1-repass.png`: rough 0.6 with occasional re-passes; more re-passes; a mindmap
  whose bold branches get more; none, for comparison.
- `round5-2-brush.png`: pie, bars and venn with brush-painted fills; pie with hachure.
- `round5-3-dots.png`, `round5-4-dots-zoom.png`: hand-filled state dots, two seeds.

Round 4:

- `round4-1-lines.png`: rough at 0.6 and 0.75; double at ~2 and ~3 units apart.
- `round4-2-fills.png`: pie with hachure (default), colour off the lines, double line;
  `states` with its dots in between neat and rough.
- `round4-3-fonts-same-width.png`: six faces sized to set the same text at the same width.
- `round4-4-mono.png`: Short Stack with Comic Mono.

Round 3:

- `round3-1-lines.png`: rough line at 0.5 / 0.75 / 1.0; ink at 0.75 and 0.5; close double.
- `round3-2-fills.png`: pie with colour + patterns and with hachure, bars, `states` (its
  small start and end dots stay neat).
- `round3-3-fonts.png`: nine faces.
- `round3-4-mono.png`: three handwritten monospace faces on `entities-orders`.

Round 2:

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
  on every rough `<path>` drawn for the element, in the fill layer and the stroke layer
  alike, because `interact.js` reads them from each drawn shape; `--variant` dark mode, `currentColor`, the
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

Corners: a segment along an axis over/undershoots by up to ~2 units × roughness, a
diagonal one (a diamond's side) by a third of that, so diamonds stay crisp. Shapes under
~10 units are never hatched. A **filled dot** (a state machine's start, the centre of
its end) is filled the way a hand fills one: a quick spiral scribble with a stroke about
half its radius wide, slightly squashed and lopsided, with the ring (if any) a rough loop
around it (`round5-4`).

**Re-passes.** Now and then a stroke is gone over again for part of its length, as a pen
does: a second line of the same width, overlapping the first on a stretch of 35–70 % of it and
drifting up to ~0.8 stroke widths (never more than 1.3 units) to one side in the middle, so that stretch reads as a
wider line, like more pen pressure (`round10-1`); about one re-pass in 16 drifts further
(~1.4 units) and shows as a separate stroke and rejoining at its ends, so that stretch
reads bolder (`round6-1`). `repass` is the chance per stroke (default 0.8); strokes
shorter than `repass_min` (40 units) never get one. A bold stroke (width ≥ 2.2:
terminals, emphasis, mindmap branches) gets one no more often than any other stroke, and its re-pass
drifts less (half a stroke width at most), so it reads bold without looking overdone (`round11`). This replaces round 3–4's `double` style, which
doubled every line. A curve drawn as many short segments (an arc, a pie's rim)
counts as one stroke when the segments turn less than ~30° each, so it is long enough
to get re-passes. Sketch keeps a theme's colours, weights and dash patterns and swaps
only its faces and scale, so a brand theme made from a style sheet stays recognisable
(`round10-3`).

Two line styles (`line`):

- **`rough`** (default): a constant-width stroke, as above, with re-passes.
- **`ink`**: the same centre line drawn as a filled outline whose width swells and thins
  along it, like pen pressure.

Dashed strokes stay `rough`, because a dash pattern needs a stroke. Edges shared by two
shapes (pie radii, adjacent bars) are drawn once, whatever the style: two near-identical
lines there read as a sliver of a sector. When one neighbour is dashed and the other solid
(a pie's `Everything else`), the solid one draws the shared edge, so it is never half
dotted. This needs a first pass over the scene to collect the solid edges.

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

**Painted, not traced.** No fill sits exactly inside its outline. Pattern fills (`dots`,
`hatch`, `grid`, `cross`), container washes and `paint` fills are one flat coat whose
edge is painted by hand: the outline resampled every 2.5 units and each point pushed
along its normal by two slow waves (1–4 periods round the whole outline), a little of a
faster one and a trace of noise, balanced so it spills about as often as it misses.
Near a sharp corner (under ~72°, the tip of a thin pie slice) the displacement fades out
over four amplitudes, so the paint never makes a spike or a notch there. So the paint is wrong over long
stretches, not in small wiggles: along one side it runs over the line, along another it
stops short and leaves a strip of page unpainted; one coat, no overlaps (`round8-2`). The
amount scales with the shape (9 % of its smaller side plus 1.2, at most 4.5 units).

**Paint goes under the ink.** Every fill (paint, hachure, patterns, washes) is emitted in
one layer below every stroke, as if coloured in before the lines were drawn, so no fill
ever hides a line, a neighbour's included (a pie sector's fill used to cover the radius
of the sector drawn before it). The emitter writes fills first, then strokes, then text;
the scene order still decides the order within each layer. Pattern fills keep their patterns, because they are what tells
marks apart in greyscale.

`fill` chooses what a **solid** becomes:

- **`hachure`** (default, owner's choice): loose parallel strokes at about −41°, each running past the outline at
  both ends (top-right of `round2-2`). Since the `hatch` pattern is also lines, the theme
  loader checks the two differ in direction, so the greyscale invariant
  (`docs/theme.md`) still holds. Only shapes over ~14 units and opaque; container washes
  and small dots stay flat.
- **`paint`**: one flat coat of the colour with a ragged, hand-painted edge
  (`round6-2`). Round 5's `brush` (broad overlapping strokes with gaps) was turned down.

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
handwriting reads smaller than DejaVu at the same size. `mono` is Comic Mono, a
handwritten monospace, so code, ids and entity columns still line up exactly
(`entities-orders` in `round2-4`).
Candidates, all SIL OFL 1.1, from the `@fontsource` npm packages (already used for the
emoji font), Latin subset:

| Face | Weights | Size (Latin) | Notes |
|---|---|---|---|
| **Shantell Sans** | 400, 700 | 211 kB, 191 kB | reads best (largest x-height); recommended for legibility. Subsetting and dropping its bouncy `calt` should shrink it a lot (not yet measured) |
| **Gaegu** | 400, 700 | 21 kB, 20 kB | the most handwritten; small and light, so it needs a size step more than the rest |
| Mali | 400, 700 | 36 kB each | rounded, legible, close to Shantell; a good middle |
| Short Stack | 400 | 53 kB | wide and very legible; childlike; bold synthetic |
| Delius | 400, 700 | 44 kB | tidy, almost a text face |
| Itim | 400 | 80 kB | heavy, marker-like |
| Neucha | 400 | 24 kB | narrow, pen-like |
| Indie Flower | 400 | 34 kB | very handwritten, uneven baseline; weak at small sizes |
| Gochi Hand | 400 | 33 kB | bold marker; tight |
| Kalam | 400, 700 | 29 kB each | handwritten but slanted (round 2) |
| Comic Neue, Patrick Hand, Architects Daughter | | | round 2, not preferred |

### A handwritten monospace

`mono` (code, entity columns, packet fields) needs fixed advances, and there are
handwritten ones (`round3-4`):

| Face | Licence | Weights | Size | Notes |
|---|---|---|---|---|
| **Comic Mono** | MIT | 400, 700 | 19 kB, 21 kB | upright, legible, matches a casual sans; **chosen** |
| Fantasque Sans Mono | OFL | 400, 700 | 168 kB | neat, slightly calligraphic |
| Monaspace Radon | OFL | 400, 700 | 95 kB | GitHub's handwritten mono; cursive, reads as italic |

Caveat (round 1) is dropped: too small and hard to read. Coming Soon and Schoolbell are
Apache-2.0, not OFL, so they were left out. None covers `→` or `✓`; the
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
roughness = 0.6     # 0–2; 0.5 neat, 1 loose, 2 on the train
line = "rough"      # or "ink" (pen pressure)
repass = 0.8        # chance a stroke is partly gone over again; 0 for never
repass_min = 40     # strokes shorter than this (user units) are never re-passed
fill = "hachure"    # or "paint" (flat coat, ragged edge)
hachure_gap = 5.0   # user units between fill strokes
# seed: none here. A fresh one per render; pin it with --seed or the document.
```

…plus a bundled **`sketch` theme**, which also lightens the mindmap's branch taper from
6 / 3 / 1.5 to 3.5 / 2.2 / 1.5 (re-passes already make the thick branches heavier;
`round9-3`) (default + `[sketch] on` + the hand face), so the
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

## Decisions

Taken by the owner (2026-12-18):

- Roughness **0.6** by default, 0–2 allowed.
- Face: **Shantell Sans**; mono: **Comic Mono** (MIT, its licence in `fonts/LICENSE`).
- Line: `rough` by default, with occasional partial re-passes (bold strokes no more often than
  others, and with less drift);
  `ink` available.
- Solid fills: `hachure` by default; `paint` available.
- Re-passes: frequent and long (0.8), never on strokes under 40 units.
- `"sketch": true` (and `--sketch`) works on top of any theme; there is also a bundled
  `sketch` theme.
- Standalone SVG embeds a subset `@font-face` of the faces it uses.
- Random by default with a seed for tests and committed output; shared edges drawn once,
  solid over dashed; filled dots hand-scribbled.

Nothing is open once round 7 is accepted. Next: the implementation plan.
