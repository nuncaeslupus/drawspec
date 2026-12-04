# Drawspec — Plan (annotated edition)

> Generated 2026-12-04. This is the document with a **note slot** after every section that has text of its own. Read it in any Markdown app. To annotate, replace the `_(your notes…)_` placeholder under any section. When done, send the file back — notes are acted on.

---

# Plan

## Preamble & scope

**Date**: 2026-12-04
**Specification**: `arsenal/project/BROWSER/spec.md` (from `docs/proposals/browser.md`)
**Author**: drawspec
**Revision**: 1
**Status**: approved (2026-12-04, revision 1) — without annotations
**Revision log**:
- r1 — first draft

<!-- -->

> **✎ Notes** · `PLAN · intro`
> _(your notes here — replace this line)_

## Technical solution

### Architecture overview

The page talks to `drawspec.js`, which owns one Web Worker. The worker boots Pyodide from
the pinned CDN version, loads `fonttools`, installs the drawspec wheel served next to the
page, and calls `drawspec.browser.handle` with a JSON request. The response comes back as
a JSON string; the page draws the SVG or shows the error and the line its pointer names.

<!-- -->

> **✎ Notes** · `PLAN › Architecture overview`
> _(your notes here — replace this line)_

### Data flow

1. Editor change → debounce 300 ms → `ds.render(doc, opts)`.
2. `drawspec.js` keeps one in-flight and at most one queued request; a newer request
   resolves the queued one `{superseded: true}`.
3. Worker → `handle(request_json)` → `render` / `render_text` → JSON string back.
4. Page swaps the SVG in, or dims the last good drawing and shows the refusal.

<!-- -->

> **✎ Notes** · `PLAN › Data flow`
> _(your notes here — replace this line)_

### State changes

| Service | Database | Change | Description |
|---------|----------|--------|-------------|
| Python package | — | CREATE | `src/drawspec/browser.py` |
| Pages site | — | CREATE | `docs/playground/` (page, loader, worker); wheel added at deploy, not committed |
| CI | — | CREATE | Pyodide parity job; Pages deploy workflow |
| Pages site | — | UPDATE | deploy moves from branch-folder Jekyll to a workflow that also builds Jekyll |

<!-- -->

> **✎ Notes** · `PLAN › State changes`
> _(your notes here — replace this line)_

### Technology choices

| Choice | Justification |
|--------|--------------|
| Pyodide (pinned, jsDelivr CDN) | runs the unchanged package; owner decision 1 |
| Web Worker | slow documents take seconds; the page must not freeze |
| Plain ES modules, `<textarea>` editor | no build step, no npm dependency in the site |
| `CompressionStream("deflate-raw")` for share URLs | built into browsers; no library |
| Playwright (pre-existing in CI images) for page tests | drives real Chromium for timing and behaviour gates |

<!-- -->

> **✎ Notes** · `PLAN › Technology choices`
> _(your notes here — replace this line)_

### Out of scope

- PNG in the browser (`resvg-wasm`), CodeMirror/schema completion, offline caching.
- Phases 2–4 of the proposal (interactivity, role-driven behaviour, embedding).
- Any change to kinds, schema, layout or the CLI.

<!-- -->

> **✎ Notes** · `PLAN › Out of scope`
> _(your notes here — replace this line)_

## Implementation tasks

| T# | Description | Service | Size | Depends | Gate | Tests |
|----|-------------|---------|------|---------|------|-------|
| T1 | `drawspec.browser.handle`: JSON request → JSON response (`svg`/`text`/`error` with pointer, `warnings`), theme by name or TOML text | `src/drawspec/browser.py` | S | — | `test_failures == 0` | `test_handle_valid_flow_returns_svg`, `test_handle_refusal_returns_error_with_pointer`, `test_handle_text_output_returns_text`, `test_handle_theme_toml_applies_theme`, `test_handle_bad_request_returns_request_error` in `tests/test_browser.py` — each asserts the response shape of spec § 5 |
| T2 | Node harness: render every `docs/reference/*.json` through `handle` under Pyodide, theme files mounted, compare with native; `make pyodide-check` | `tools/pyodide/`, `Makefile` | M | T1 | `pyodide_svg_mismatches == 0` | `tools/pyodide/parity.mjs` exits non-zero on any mismatch and prints the first differing document |
| T3 | `drawspec.js` + `worker.js`: `load`, `render`, `renderText`, latest-request-wins with `{superseded: true}` | `docs/playground/` | M | T1 | `test_failures == 0` | `test_loader_render_returns_svg`, `test_loader_refusal_resolves_error`, `test_loader_superseded_request_resolves_superseded` in `tests/test_playground.py` (Playwright; skipped without a browser unless `DRAWSPEC_REQUIRE_BROWSER=1`, which the gate and CI set) |
| T4 | Playground page: two panes, 300 ms debounce, kind picker from `drawspec.examples`, theme picker, light/dark, text toggle, share URL, load progress | `docs/playground/index.html` | M | T3 | `playground_cold_first_render_ms <= 8000` | `test_page_first_render_within_budget`, `test_page_refusal_marks_line`, `test_page_share_url_round_trips` in `tests/test_playground.py` |
| T5 | `make playground` (wheel + examples into `docs/playground/`), Pages deploy workflow building Jekyll + playground, CI job running T2 and T3/T4 tests | `Makefile`, `.github/workflows/` | M | T2, T4 | `ci_failed_jobs == 0` | the workflow itself: parity job and playground tests green on the PR |
| T6 | Repository upkeep: README link, `docs/guide.md` section, `llms.txt`, `AGENTS.md`, `CHANGELOG.md`, proposal marked built | docs | S | T5 | `stale_doc_mentions == 0` | grep for the playground URL in each listed file |

**Status legend**: ☐ not started · ◐ in progress · ☑ merged

**Merge order**: T1, then T2/T3 (parallel), then T4, T5, T6
**Branch pattern**: `claude/browser-T<N>-description` from the default branch

<!-- -->

> **✎ Notes** · `PLAN › Implementation tasks`
> _(your notes here — replace this line)_

### Dependency graph

Generated from the **Depends** column — never drawn by hand.

```drawspec
{"version": 1, "kind": "flow", "title": "Task dependencies",
 "nodes": [
  {"id": "T1", "text": "T1\ndrawspec.browser.handle: JSON reque…"},
  {"id": "T2", "text": "T2\nNode harness: render every docs/ref…"},
  {"id": "T3", "text": "T3\ndrawspec.js + worker.js: load, rend…"},
  {"id": "T4", "text": "T4\nPlayground page: two panes, 300 ms…"},
  {"id": "T5", "text": "T5\nmake playground (wheel + examples i…"},
  {"id": "T6", "text": "T6\nRepository upkeep: README link, doc…"}
 ],
 "edges": [
  {"from": "T1", "to": "T2"},
  {"from": "T1", "to": "T3"},
  {"from": "T3", "to": "T4"},
  {"from": "T2", "to": "T5"},
  {"from": "T4", "to": "T5"},
  {"from": "T5", "to": "T6"}
 ]}
```

<!-- -->

> **✎ Notes** · `PLAN › Dependency graph`
> _(your notes here — replace this line)_

## Evidence log

| T# | Gate | Measured | Command | SHA | Env | Date |
|----|------|----------|---------|-----|-----|------|

<!-- -->

> **✎ Notes** · `PLAN › Evidence log`
> _(your notes here — replace this line)_

## Sign-off

- [x] Plan approved by the owner (2026-12-04)
- [ ] Ready for execution

<!-- -->

> **✎ Notes** · `PLAN › Sign-off`
> _(your notes here — replace this line)_

