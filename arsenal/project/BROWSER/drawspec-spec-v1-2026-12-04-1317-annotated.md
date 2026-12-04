# Drawspec — Specification (annotated edition)

> Generated 2026-12-04. This is the document with a **note slot** after every section that has text of its own. Read it in any Markdown app. To annotate, replace the `_(your notes…)_` placeholder under any section. When done, send the file back — notes are acted on.

---

# Spec

## Preamble & scope

**Date**: 2026-12-04
**Source**: `docs/proposals/browser.md` (accepted by the owner, PR #230) — the full design;
this file is its phase 1 in the arsenal format, for approval.
**Revision**: 1
**Status**: approved (2026-12-04, revision 1) — without annotations
**Revision log**:
- r1 — phase 1 of the accepted proposal; owner decisions 1–3 recorded there (CDN, `main`, Pages by workflow)

<!-- -->

> **✎ Notes** · `SPEC · intro`
> _(your notes here — replace this line)_

## §1 Problem statement

drawspec needs Python on the machine that renders. A reader trying it, a docs author and
an LLM answer shown in a browser all stop at that install. Phase 1 makes drawspec run in a
browser, unchanged, and puts a live playground on the project's Pages site.

<!-- -->

> **✎ Notes** · `SPEC §1`
> _(your notes here — replace this line)_

## §2 Systems & Impact

- New: `src/drawspec/browser.py` (one JSON-in/JSON-out entry point), `docs/playground/`
  (loader, worker, page), a Node harness under `tools/pyodide/`, a Pages workflow and a CI job.
- Unchanged: every kind, the schema, layout, the CLI, the core dependency (`fonttools` only).

<!-- -->

> **✎ Notes** · `SPEC §2`
> _(your notes here — replace this line)_

## §3 Options

1. Rewrite in JavaScript — rejected by the owner (two implementations drift).
2. Server-side rendering API — rejected: needs hosting; the format's promise is local.
3. **Unchanged Python under Pyodide in a Web Worker** — measured feasible: 221/227 references
   render unmodified; cold start ≈ 4–5 s, median redraw 34 ms, ≈ 7.8 MB first visit.

<!-- -->

> **✎ Notes** · `SPEC §3`
> _(your notes here — replace this line)_

## §4 Recommendation

Option 3, as `docs/proposals/browser.md` § Phase 1 specifies.

<!-- -->

> **✎ Notes** · `SPEC §4`
> _(your notes here — replace this line)_

### Success criteria

- `pyodide_svg_mismatches == 0` over all `docs/reference/*.json` (byte-identical to native).
- `playground_cold_first_render_ms <= 8000` in headless Chromium on CI.
- `playground_typical_redraw_ms <= 100` after warm-up.
- A refusal shows its message and the line its JSON pointer resolves to.
- A shared URL reopens the same document, theme and view.
- Core install unchanged: `fonttools` only.

<!-- -->

> **✎ Notes** · `SPEC › Success criteria`
> _(your notes here — replace this line)_

## §5 Contracts

**Python** — `drawspec.browser.handle(request_json: str) -> str`:

```json
// request
{"document": "{…JSON text…}", "theme": "default", "theme_toml": null, "output": "svg"}
// response: exactly one of svg / text / error, plus warnings
{"svg": "<svg …>", "warnings": ["…"]}
{"error": {"type": "DocumentError", "message": "…", "pointer": "/nodes/3/text"}, "warnings": []}
```

`output` is `"svg"` or `"text"`. Malformed request JSON is an `error` of type `RequestError`.

**JavaScript** — `docs/playground/drawspec.js`:

```js
const ds = await load({ indexURL });        // rejects only on runtime/network failure
await ds.render(doc, { theme, themeToml }); // → {svg, warnings} | {error} | {superseded: true}
await ds.renderText(doc, opts);             // → {text, warnings} | {error} | {superseded: true}
```

Latest request wins per `load()` instance: a queued request replaced by a newer one resolves
`{superseded: true}`.

**Playground URL** — `#v1:` followed by base64url(deflate(JSON `{doc, theme, view}`)).

<!-- -->

> **✎ Notes** · `SPEC §5`
> _(your notes here — replace this line)_

## §6 Risks & Validation

| Risk | L | I | Mitigation | Rollback |
|---|---|---|---|---|
| Pyodide output differs from native (float formatting, ordering) | L | H | T2's byte-equality harness in CI | pin Pyodide to the last passing version |
| CDN outage or version removal | L | M | exact version pinned; harness accepts a local `indexURL` | self-host (decision 1's alternative) |
| Cold start over budget on slow machines | M | M | progress line; precompiled `.pyc` later | none: correctness unaffected |
| Pages switch breaks the current Jekyll site | M | M | build Jekyll in the same workflow; check the site after deploy | revert the workflow, restore branch-folder deploy |
| Cloud sandbox cannot reach jsDelivr `/pyodide/` | H | L | harness takes the npm `pyodide` package and a PyPI `fonttools` wheel; CI on GitHub has network | — |

<!-- -->

> **✎ Notes** · `SPEC §6`
> _(your notes here — replace this line)_

