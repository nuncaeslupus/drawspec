# EMBED: Specification

**Date**: 2026-12-05
**Source**: `docs/proposals/browser.md` § Phase 4 (outline accepted with the proposal, PR #230)
**Revision**: 1
**Status**: approved (2026-12-05, revision 1): A + B with `.dark.svg`; C, then D's Sphinx directive and pandoc filter, built afterwards on the owner's ask (2026-12-06); remark/Docusaurus deferred
**Revision log**:
- r1: first draft of phase 4 (embedding)

## 1. Problem statement

People reach for Mermaid because a fence in their Markdown becomes a drawing with no
extra step. drawspec needs the same in the places its readers write: docs sites
(MkDocs and any Python-Markdown site) and GitHub repositories. The outline's rule
holds: pre-render at build time, so readers download SVG, not Python.

What exists today:
- `render(document, profile="inline")` already targets Markdown: no `<style>` except a
  scoped one, `currentColor` ink that follows the page into dark mode, and content-digest
  ids, so two drawings on one page don't collide.
- `standalone` profile resolves ink for use in `<img>`. PNG has a `dark` background that
  swaps the ink (`export.py`); SVG has no dark variant.
- `drawspec.js` (phase 1) loads Pyodide and renders in the browser; `interact.js`
  (phases 2–3) enhances a drawn SVG.
- No Markdown extension, no MkDocs plugin, no Action, no multi-file command.

**What we can't match:** GitHub renders Mermaid fences natively in READMEs, issues and
PRs. No plugin can make GitHub do that for drawspec. On GitHub the answer is a
committed SVG referenced from Markdown, kept fresh by the Action.

## 2. Candidates

| Candidate | Where it works | Reader cost | Size |
|---|---|---|---|
| **A. Python-Markdown extension + MkDocs plugin** | MkDocs, Material for MkDocs, any Python-Markdown site | Inline SVG only | M |
| **B. `drawspec build` + GitHub Action + pre-commit hook** | GitHub READMEs and docs, any repo | One `.svg` per drawing | M |
| **C. Client-side fallback** (`drawspec.js` turns fences into drawings on load) | Any static page that can't pre-render | Pyodide download (~7 MB) once | S |
| D. Sphinx directive, pandoc filter, remark/Docusaurus | Those toolchains | Inline SVG | S–M each |

## 3. Recommendation

Build **A** and **B** now. Defer **C** and **D**. C ships the runtime to every reader,
which the outline set out to avoid, and the playground already covers trying a
document. D waits for a user who asks.

### A. Markdown extension and MkDocs plugin

- A ` ```drawspec ` fence holds a JSON document. It becomes the `inline` SVG in the
  page. Fence options: `theme=`, `items` (adds the phase-2 tags), `alt=` (overrides the
  title as the accessible name).
- Python-Markdown extension `drawspec.markdown` (works with `pymdownx.superfences` as a
  custom fence too), and an MkDocs plugin `drawspec` that registers it and takes
  site-wide defaults (`theme`, `items`, `on_error`).
- `interact: true` in the plugin copies `interact.js` into the site and enhances every
  tagged drawing. Opt-in, default off.
- A refusal fails the build with the Markdown file, the fence's line and the pointer.
  `on_error: warn` instead draws the message in a box and logs a warning.
- Packaged inside `drawspec` behind an extra: `pip install 'drawspec[mkdocs]'`. No new
  package.

### B. `drawspec build`, Action, pre-commit

- `drawspec build [PATHS…] [--check]`: render every `*.drawspec.json` to a sibling
  `.svg` (`standalone`, because `<img>` can't inherit page ink). `--check` writes
  nothing and exits 1 listing stale or missing SVGs.
- `--dark` also writes `name.dark.svg` with light ink, for GitHub's
  `<picture><source media="(prefers-color-scheme: dark)">`. This needs the PNG
  ink swap made available to SVG.
- A composite Action at the repo root: `uses: nuncaeslupus/drawspec@v0`. Inputs:
  `paths`, `mode: check | write`, `dark`, `version`. It installs drawspec from PyPI
  pinned to the Action's release. In `write` mode it only writes files; committing is
  the workflow's next step, so the Action needs no write token.
- `.pre-commit-hooks.yaml` with a `drawspec-build` hook (`build --check`).

### Success criteria

- A fixture MkDocs site with every reference document as a fence builds; each page's
  SVG equals `render(document, profile="inline")` byte for byte.
- A bad fence fails the build naming file, line and pointer; with `on_error: warn` the
  build passes and logs it.
- `drawspec build --check` exits 0 after `build`, and 1 after any document changes.
- The Action runs in this repo's CI on `docs/` fixtures, in both modes.
- No change to any default SVG (`default_svg_changes == 0`).

## 4. Questions for the owner

1. **Scope.** A and B, deferring C and D (recommended)? A only? Or A, B and C?
2. **GitHub dark mode.** Write a `.dark.svg` beside each drawing behind `--dark`
   (recommended), or light-only for now?
