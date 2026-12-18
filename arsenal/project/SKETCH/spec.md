# SKETCH: Specification

**Date**: 2026-12-18
**Source**: `docs/proposals/sketch.md` (merged in PR #326)
**Revision**: 1
**Status**: approved (2026-12-18, revision 1): approved by the owner after eleven rounds of mockups — without annotations
**Revision log**:
- r1: the proposal, as merged

## 1. Problem statement

drawspec draws clean, exact diagrams. People also want a hand-drawn look, for slides,
whiteboard-style docs and drafts, where "this is a sketch" is the message. The full
problem, mockups and decisions are in `docs/proposals/sketch.md`; this file only keeps
the workspace's review record and the contracts and risks the plan needs.

## 2. Candidates

One candidate, settled over eleven mockup rounds: a pass at emit time over the finished
scene, so no kind's layout changes. Rejected alternatives (an SVG filter, rough.js in the
browser, per-kind drawing) are in the proposal's "Refused, and why".

## 3. Recommendation

Build the proposal as approved: the `[sketch]` settings, the rough stroke and fill pass,
Shantell Sans and Comic Mono bundled, a `sketch` theme, seeds pinned where output is
committed or compared.

### Success criteria

- With sketch off, no output changes: `default_svg_changes == 0` over every reference
  document and golden file.
- With a seed, output is byte-identical across runs and machines (Pyodide included);
  adding one node leaves every other element's path data unchanged.
- No stroke is hidden by a fill: every fill path precedes every stroke path in the SVG.
- Every shared edge is drawn once; a solid edge wins over a dashed one.
- Text is never displaced, and boxes fit text measured in the sketch face.
- Standalone SVG and PNG render in Shantell Sans with no font installed; `inline` SVG
  passes `check_embedding_safety` unchanged.
- Every reference document renders with `--sketch` under every bundled theme.

## 4. Questions for the owner

None open. Every decision is listed in the proposal's "Decisions".

## 5. Contracts

### Document and CLI

- Document field `sketch`: `true`, or an object with the `[sketch]` keys below plus
  `seed` (integer ≥ 0). Absent or `false`: today's output, byte for byte.
- CLI: `--sketch` and `--seed N` on `render`, `export` and `build`; the MCP render tool
  takes `sketch` and `seed`.
- Theme table `[sketch]`: `on` (bool), `roughness` (0–2, default 0.6), `line`
  (`rough` | `ink`), `repass` (0–1, default 0.8), `repass_min` (default 40), `fill`
  (`hachure` | `paint`), `hachure_gap` (default 5.0). Unknown keys and out-of-range values
  are `ThemeError`s naming the key.
- Precedence: CLI over document over theme.

### Output

- Root `<svg>` carries `data-ds-seed="N"` when sketch is on.
- Each element becomes a `<g>` of rough `<path>`s; every path carries the element's
  `--items` `data-ds-*` attributes.
- Layer order: all fills, then all strokes, then all text.
- `standalone` embeds a subset `@font-face` of the sketch faces; `inline` never does.

### Bundled files

- `fonts/hand.ttf`, `fonts/hand-bold.ttf` (Shantell Sans, OFL 1.1), `fonts/hand-mono.ttf`
  (Comic Mono, MIT); licences appended to `fonts/LICENSE`.
- `themes/sketch.toml`: sketch on, hand faces, type scale one step up, mindmap taper
  3.5 / 2.2 / 1.5.

## 6. Risks & Validation

| Risk | Likelihood | Impact | Mitigation | Validation |
|------|-----------|--------|------------|------------|
| Sketch code path leaks into default output | Low | High | All sketch code behind one `if` in emit; off means the old function runs | golden suite unchanged (unit) |
| Float drift makes seeded output differ between CPython and Pyodide | Medium | Medium | Round every coordinate through `format_number`; RNG is `random.Random`, seeded from SHA-256 | Pyodide parity test in the browser job (integration) |
| Wheel size grows with three fonts | Medium | Low | Latin subset only (~120 kB each), measured in CI | wheel size check (manual) |
| Rough strokes poke outside the canvas | Medium | Low | `ink_inset` grows by the maximum displacement | bounds test over all references (unit) |
| `@font-face` in standalone trips a consumer's sanitiser | Low | Medium | Only in `standalone`; `inline` unchanged and still checked | embedding-safety tests (unit) |
| Unseeded output churns committed files | Medium | Medium | build, Action, pre-commit, MkDocs, Sphinx, pandoc and the gallery pin seed 0 | `build --check` twice gives no diff (integration) |

Rollback: sketch is opt-in, so reverting its PRs removes the feature with no data to migrate.
