# Proposal: drawspec in the browser

Status: **built** (phase 1, 2026-12-04; owner decisions settled the same day). Phase 2 built
the same day from `arsenal/project/INTERACT/` (opt-in `data-ds-*` attributes, `interact.js`). Phase 3 built 2026-12-05 from `arsenal/project/ROLES/`: an item's `link`, and stepping through a `sequence` or `gitgraph`; collapsing a `decision`'s branches is deferred. Phase 4 built 2026-12-05 from `arsenal/project/EMBED/`: the MkDocs plugin and Markdown extension, `drawspec build` with `--dark` and `--check`, the GitHub Action and a pre-commit hook; then the client-side fallback (`docs/playground/fences.js`) and MCP `profile`. Then, 2026-12-06, the Sphinx directive and the pandoc filter. Phase 1 is specified in full; phases 2–4 are outlines, each to get its
own proposal before it is built. Size **M** for phase 1 (no change to the format or to
layout; one loader, one page, one CI job).

## Why

Mermaid's reach comes from one thing: a fenced block in a page becomes a drawing with no
install. drawspec today needs Python on the machine that renders. A reader who wants to try
it, an author writing in a docs site, and an LLM answer shown in a browser all stop at that
step.

## Owner decisions (2026-12-04)

* **Stay in Python.** No JavaScript rewrite: one implementation, so the browser draws
  byte-for-byte what the CLI draws, and every fix lands once.
* **Keep the essence.** No coordinates, the same document, the same refusals. Anything
  interactive is declared by role or field, never by position.
* **Order:** Pyodide runtime and a live playground first; then light interactivity on the
  rendered SVG; then role-driven interactivity; then embedding (Markdown/MkDocs, GitHub
  Action).

## Feasibility — measured

Run on 2026-12-04 in Node 22 with Pyodide 0.28.3 (CPython 3.13, the build Pyodide's CDN
serves today), the wheel built from `main` at 0.4.3, unmodified.

**Dependencies.** The core needs `fonttools` only, which is pure Python and ships in
Pyodide's own package set. Everything else imported is standard library (`tomllib`,
`hashlib`, `difflib`, `unicodedata`, … all present in Pyodide). Text is measured from the
bundled TTFs through `fontTools`, so there is no browser font measuring to replace and no
system font to miss. The extras do not travel: `resvg-py` (PNG) is a native wheel and `mcp`
is a server; neither is imported on the render path.

**Correctness.** 221 of the 227 documents in `docs/reference/` render. The 6 that fail name
a theme file by a relative path (`docs/reference/themes/donut.toml`, …) that was not copied
into the virtual file system — a test-harness gap, not a runtime one.

**Speed** (Node, one machine; native CPython on the same machine for comparison):

| Step | Pyodide | Native |
|---|---:|---:|
| Boot the interpreter | 2.1 s | — |
| `import drawspec` (cold, no `.pyc`) | 2.1 s | 1.2 s |
| First render (`argument-congestion`) | 0.54 s | 0.04 s |
| Median render, after the first | 34 ms | — |
| Slowest (`flow-loops-town`) | 3.8 s | 2.4 s |

So: a cold start of about 4–5 s, then most diagrams redraw faster than a keystroke. The
slow documents are slow natively too; the runtime adds about 1.6×.

**Payload** (transfer size, gzip):

| Part | Size |
|---|---:|
| `pyodide.asm.wasm` | 2.8 MB |
| `python_stdlib.zip` (already compressed) | 2.4 MB |
| `pyodide.asm.js` + loader | 0.2 MB |
| `fonttools` wheel | 1.1 MB |
| `drawspec` wheel (of which fonts 0.7 MB, schema 0.3 MB) | 1.3 MB |
| **Total, first visit** | **≈ 7.8 MB** |

Cached after the first visit. That is heavy beside Mermaid (≈ 1 MB) and acceptable for a
playground and for docs sites, which is phase 1's audience; it is why embedding (phase 4)
pre-renders at build time instead of shipping the runtime to every reader.

## Phase 1 — runtime and playground

### 1a. The browser runtime: `drawspec.js`

A small ES module (no build step, no framework) that owns Pyodide and exposes three calls:

```js
import { load } from "./drawspec.js";
const ds = await load();                    // boots Pyodide in a Web Worker, installs drawspec
const { svg, warnings } = await ds.render(doc, { theme, profile });  // doc: object or JSON text
const { text } = await ds.renderText(doc);  // the text form, where the kind has one
```

* **A Web Worker, always.** The slowest documents take seconds; the page must never freeze.
  The worker holds the interpreter; the module posts documents and receives strings.
* **Errors are data, not exceptions in the console.** A refusal comes back as
  `{ error: { type, message, pointer } }` — `DocumentError`'s JSON pointer included — so a
  caller can mark the line. Only a runtime failure (load, network) rejects the promise.
* **Latest request wins, per `load()` instance.** While a render runs, a newer request
  replaces the queued one; the replaced request's promise resolves to
  `{ superseded: true }` (it never hangs or rejects). Typing fast never queues a backlog.
  Two instances are two workers and do not supersede each other.
* **Themes:** bundled theme names work as in the CLI. A theme given as TOML text is written
  into the worker's file system and passed by path. No URL fetching from inside Python.
* **No PNG in phase 1.** The page can offer "download SVG"; PNG through `resvg-wasm` with the
  bundled fonts is a later, separate item (same renderer as `drawspec[png]`, so the same
  pixels).

**Where things load from.** Pyodide from its official CDN (`cdn.jsdelivr.net/pyodide/`),
pinned to one version. `fonttools` through Pyodide's `loadPackage`. drawspec as the wheel
built by CI from the commit that built the page, served next to it — so the playground on
`main` always runs `main`, and a page never mixes a loader and a wheel from different
versions. (The alternative, `micropip.install("drawspec==X")` from PyPI, only serves
releases; see decision 2.)

**Python side.** One new module, `drawspec/browser.py`, with a single function the worker
calls: take JSON text and options, return a JSON string `{svg | text | error, warnings}`.
It is plain Python, tested by the ordinary suite, and it is the only Python this phase adds.
No change to any kind, to the schema or to layout.

### 1b. The playground: `docs/playground/`

One static page on the project's GitHub Pages site.

* **Two panes:** the JSON on the left, the drawing on the right; below the drawing, the
  error or warnings. A plain `<textarea>` with line numbers in phase 1 — no editor
  dependency. (CodeMirror with the published JSON Schema for completion is a follow-up.)
* **Live:** render 300 ms after the last keystroke. On a refusal the last good drawing stays,
  dimmed, and the message names the line the pointer resolves to.
* **Start from something:** a kind picker loads each kind's minimal document from
  `drawspec.examples`, so the page teaches the format the way `drawspec example` does.
* **Theme picker** (bundled themes), **light/dark** page switch (the inline profile already
  draws in `currentColor`), **text form** toggle for kinds that have one.
* **Share by URL:** the document compressed into the URL fragment. Nothing is sent to a
  server; there is no server.
* **Honest loading:** a progress line while the runtime boots ("loading Python… 4 s"), so
  the first visit does not look broken.

### 1c. Build and CI

* `make playground` builds the wheel, copies it and `drawspec.js` into `docs/playground/`,
  and writes the example list. The wheel is not committed; Pages is deployed by a workflow
  that runs this target.
* **One Node job in CI** runs the reference documents through the real Pyodide runtime
  (the harness used for the measurements above, with theme files mounted) and compares the
  SVG with the native render of the same commit. Byte equality is the test: it is the claim
  this whole proposal rests on.
* The Pyodide version is pinned in one place; a bump is a PR that this job checks.

### 1d. Acceptance

1. All 227 reference documents render in Pyodide, byte-identical to the native SVG.
2. Playground on Pages: first drawing within 8 s on a cold cache on a laptop, redraws of a
   typical document under 100 ms, page responsive while a slow document renders.
3. A refusal shows its message and the line of its pointer.
4. A shared URL reopens the same document, theme and view.
5. Core install unchanged: `fonttools` only. No new runtime dependency for Python users.

### 1e. Repository upkeep (per `CLAUDE.md`)

The PR that builds phase 1 also updates `README.md` (a "try it in the browser" link),
`docs/guide.md` (a section on the playground and `drawspec.js`), `llms.txt`, `AGENTS.md`
(the playground as a place to check a document), `CHANGELOG.md` (Unreleased), and this
file's row in `README.md` here.

## Phase 2 — light interactivity on the drawn SVG (built, 2026-12-04)

Plain JavaScript over the SVG drawspec already emits, opt-in, no change to the drawing
itself:

* Hover a node: highlight it and its edges, fade the rest.
* Tooltips from each item's `description`.
* Light/dark follows the page (the inline profile already uses `currentColor`; how theme
  accents adapt is for the phase's proposal).

Needs: the emitted SVG carries no item ids today (no `<g>` per node, no `data-`
attributes), so a stable id and `data-` attributes per item (node id, edge endpoints, role)
are the one Python change, and the first thing that phase's proposal must design.

## Phase 3 — role-driven interactivity (built: links and stepping, 2026-12-05)

Built from `arsenal/project/ROLES/`: an optional `link` on the items of the tagged kinds,
drawn as `<a href>` in every SVG and as `<url>` in text, http(s), relative and `#fragment`
only; and `enhance(svg, { step: true })` with the playground's Step and Previous for
`sequence` and `gitgraph` (whose items are now tagged). Collapsing a `decision`'s branches
is **deferred**: each collapsed state would have to be laid out again, which is a
re-render, not light interactivity. The outline as first written:

Interaction declared in the document, by meaning, never by position. Candidates, each to
be checked against real figures before it is designed: collapse a `decision`'s branches; a
`link` on an item; step through a `sequence` or a `gitgraph` in order. The rule from the
format holds: what cannot be drawn well is refused, and the static SVG remains complete
without the script.

## Phase 4 — embedding (built: MkDocs and GitHub, 2026-12-05)

Pre-render at build time, so readers download SVG, not Python:

* **Markdown / MkDocs plugin:** ` ```drawspec ` fences become inline SVG during the site
  build (native Python, no Pyodide).
* **GitHub Action:** render the `*.drawspec.json` files in a repository (`drawspec build`) and
  commit or attach the SVG.
* **Client-side fallback** (built, `fences.js`): a page that cannot pre-render includes it and turns
  fences into drawings on load, Mermaid-style, paying the runtime cost once.

## Decisions for the owner — all decided 2026-12-04, as proposed

1. **Pyodide from the CDN or self-hosted on Pages.** Proposed: CDN (cached across sites,
   nothing to commit). Self-hosting adds about 13 MB to the Pages deploy and removes the
   dependency on a third-party CDN (not on the network: offline use would also need a
   service worker cache). — *Decided: CDN.*
2. **The playground's drawspec: built from `main` or the latest release.** Proposed: `main`,
   so a fix is visible as soon as it merges. Releases-only would load from PyPI and need no
   wheel in the deploy, but lags the docs it sits beside. — *Decided: `main`.*
3. **Pages deploy by workflow** (needed to build the wheel) instead of today's
   branch-folder Jekyll build. Proposed: yes; the Jekyll pages are built in the same job.
   — *Decided: yes.*
