# SKETCH: Plan

**Date**: 2026-12-18
**Specification**: `arsenal/project/SKETCH/spec.md` (full design: `docs/proposals/sketch.md`)
**Author**: Claude, for Ivan
**Revision**: 1
**Status**: approved (2026-12-18, revision 1) — without annotations
**Revision log**:
- r1 — first draft

---

## Technical solution

### Architecture overview

A new module `src/drawspec/sketch.py` holds the pure drawing maths: seeded generators,
rough lines, loops, re-passes, hachure, paint and dots. `emit.py` calls it from
`_bare_element` when sketch is on, and collects each element's output into three
layers (fills, strokes, text) that `emit()` writes in that order. Layout, kinds and
`Scene` are untouched. Settings come from the theme's `[sketch]` table, the document's
`sketch` field and the CLI, resolved once in `render.py` into a frozen `SketchConfig`.

### Data flow

document + theme → layout → `Scene` → `emit(scene, theme, profile, sketch=cfg)` →
per primitive: `sketch.rng(seed, primitive)` → rough paths → layers → SVG.
`standalone` adds a subset `@font-face`; `export.render_png` hands resvg the bundled
font files, so PNG needs nothing installed.

### State changes

| Service | Database | Change | Description |
|---------|----------|--------|-------------|
| package | — | CREATE | `sketch.py`, `themes/sketch.toml`, three font files |
| package | — | UPDATE | `emit.py`, `render.py`, `theme.py`, `cli.py`, `mcp.py`, `export.py`, schema |

### Technology choices

| Choice | Justification |
|--------|--------------|
| `random.Random` seeded from SHA-256 of (seed, primitive) | stdlib, same sequence in CPython and Pyodide; one primitive's change reshuffles only itself |
| fontTools for subsetting (already a dependency) | latin subset keeps the wheel small and the embedded face small |
| No new runtime dependency | keeps Pyodide loading unchanged |

### Out of scope

- Hand-drawn text (glyphs are never wobbled); animated drawing; per-element roughness;
  remark/Docusaurus (see the proposal's "Later").

---

## Implementation tasks

| T# | Description | Service | Size | Depends | Touches | Gate | Tests |
|----|-------------|---------|------|---------|---------|------|-------|
| T1 | Settings: `[sketch]` theme table, `sketch` document field, `--sketch`/`--seed`, MCP options, schema; resolved `SketchConfig`; off changes nothing | package | M | — | `theme.py`, `render.py`, `cli.py`, `mcp.py`, `schema/` | `default_svg_changes == 0` | `test_sketch_config_out_of_range_raises_theme_error` in `tests/test_sketch_config.py` — roughness 3 is a `ThemeError` naming the key; `test_sketch_precedence_cli_over_document_over_theme` — the CLI seed wins |
| T2 | `sketch.py`: seeded RNG, rough line, loop, open path, arc-run merge, re-passes (none under `repass_min`, bold no more often, drift ≤ half width), dot spiral | package | M | — | — | `max_displacement_units <= 4.5` | `test_rough_line_same_seed_identical` in `tests/test_sketch_geometry.py` — two runs give the same points; `test_repass_short_stroke_none` — a 30-unit stroke never gets one; `test_arc_segments_merge_into_one_stroke` — a pie rim is one chain |
| T3 | Emit integration: sketch branch in `_bare_element`, fill/stroke/text layers, shared edges once (solid wins), `data-ds-*` on every path, `data-ds-seed` on root, `ink_inset` grows | package | M | T1, T2 | `emit.py` | `strokes_hidden_by_fill == 0` | `test_sketch_fills_precede_strokes` in `tests/test_sketch_emit.py` — every fill path comes before every stroke; `test_sketch_shared_edge_drawn_once`; `test_sketch_items_on_every_path` |
| T4 | Fills: hachure (default, opaque shapes over ~14 units), paint (ragged long-wave edge, corner fade), ragged patterns | package | M | T3 | `emit.py` | `reference_docs_rendering_with_sketch == all` | `test_small_shape_not_hatched` in `tests/test_sketch_fills.py`; `test_paint_edge_within_amount` — paint stays within 4.5 units of the outline |
| T5 | Fonts and theme: bundle Shantell Sans (regular, bold) and Comic Mono with licences; measurement finds them; `themes/sketch.toml` (scale one step up, taper 3.5/2.2/1.5, distinct mark fills) | package | S | T1 | `fonts/`, `themes/`, `theme.py` | `wheel_size_growth_kb <= 400` | `test_sketch_theme_loads_and_measures_hand_face` in `tests/test_sketch_theme.py` — a box fits text measured in Shantell Sans |
| T6 | Standalone font embedding: subset `@font-face` in `standalone` only; safety check allows it there; PNG via resvg uses the bundled files | package | M | T4, T5 | `emit.py`, `export.py` | `inline_embedding_violations == 0` | `test_standalone_sketch_embeds_font_face` in `tests/test_sketch_fonts.py`; `test_inline_sketch_has_no_font_face` |
| T7 | Seeds where output is committed: build, Action, pre-commit, MkDocs, Sphinx, pandoc, gallery pin seed 0; CLI, playground, MCP fresh seed, reported | package | S | T3 | `build.py`, `markdown.py`, `sphinx.py`, `pandoc.py` | `build_check_diff_files == 0` | `test_build_sketch_twice_no_diff` in `tests/test_build.py` — `build` then `build --check` exits 0 |
| T8 | Docs and registry: README, `docs/format.md`, `docs/guide.md`, `make docs`, `make schema`, AGENTS.md, llms.txt, CHANGELOG, gallery sketch entries, proposals README row; Pyodide parity check | docs | S | T4, T6, T7 | `README.md`, `docs/`, `AGENTS.md`, `llms.txt`, `CHANGELOG.md` | `docs_check_failures == 0` | `test_docs_mention_sketch` in `tests/test_docs.py` — format, guide and AGENTS name the field |

**Merge order**: T1 and T2 (parallel), T3, then T4 / T5 / T7 (parallel), T6 after T4 and T5, T8 last.
**Branch pattern**: `claude/sketch-T<N>-<topic>` from main, one PR per task.

### Dependency graph

```drawspec
{"version": 1, "kind": "flow", "title": "Task dependencies",
 "nodes": [
  {"id": "T1", "text": "T1\nSettings: [sketch] theme table, ske…"},
  {"id": "T2", "text": "T2\nsketch.py: seeded RNG, rough line,…"},
  {"id": "T3", "text": "T3\nEmit integration: sketch branch in…"},
  {"id": "T4", "text": "T4\nFills: hachure (default, opaque sha…"},
  {"id": "T5", "text": "T5\nFonts and theme: bundle Shantell Sa…"},
  {"id": "T6", "text": "T6\nStandalone font embedding: subset @…"},
  {"id": "T7", "text": "T7\nSeeds where output is committed: bu…"},
  {"id": "T8", "text": "T8\nDocs and registry: README, docs/for…"}
 ],
 "edges": [
  {"from": "T1", "to": "T3"},
  {"from": "T2", "to": "T3"},
  {"from": "T3", "to": "T4"},
  {"from": "T1", "to": "T5"},
  {"from": "T4", "to": "T6"},
  {"from": "T5", "to": "T6"},
  {"from": "T3", "to": "T7"},
  {"from": "T6", "to": "T8"},
  {"from": "T7", "to": "T8"}
 ]}
```

## Evidence log

| T# | Gate | Measured | Command | SHA | Env | Date |
|----|------|----------|---------|-----|-----|------|

---

## Sign-off

- [x] Plan approved by the owner
- [ ] Ready for execution
