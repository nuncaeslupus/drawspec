# ROLES: Specification

**Date**: 2026-12-05
**Source**: `docs/proposals/browser.md` § Phase 3 (outline accepted with the proposal, PR #230)
**Revision**: 1
**Status**: approved (2026-12-05, revision 1): A + B, C deferred; links open in the same tab
**Revision log**:
- r1: first draft of phase 3 (role-driven interactivity)

## 1. Problem statement

Phase 2 made every drawing respond to the reader in the same way: point at an item and
see what it touches. Phase 3 lets the *author* say what an item does, in the document,
by meaning. The outline names three candidates and asks that each be checked against
real figures first. The format's rule still holds: what can't be drawn well is refused,
and the static SVG stays complete without the script.

What exists today:
- Item tags (`data-ds-item`, `data-ds-from`, `data-ds-to`) on flow, states, lanes,
  sequence, tree, mindmap and entities, behind `--items`.
- No hyperlinks anywhere. No kind has a `link` field. `check_embedding_safety` refuses
  external references.
- Order is already in the document: a sequence's `messages` and a gitgraph's commits
  are lists. Gitgraph isn't tagged yet.

## 2. The three candidates, checked

| Candidate | Static SVG without a script | Drawn well? | Cost |
|---|---|---|---|
| **A. `link` on an item** | Works: SVG `<a href>` is clickable natively | Yes, nothing moves | Small: schema field, emit, safety check |
| **B. Step through in order** (sequence, gitgraph) | Complete drawing, as now | Yes: steps only fade what comes later, nothing moves | Small: JS on the existing tags, plus tagging gitgraph |
| **C. Collapse a `decision`'s branches** | Complete drawing, as now | **No**, not without a relayout. Hiding a branch in place leaves a hole and dangling edges | Large: a re-render of a filtered document per click |

## 3. Recommendation

Build **A** and **B** now. Defer **C**. It fails the "drawn well" rule unless each
collapsed state is laid out again, which is a re-render, not light interactivity. Revisit
it once there is a real figure that needs it.

### A. `link`

- An optional `link` string on nodes and edges, in the kinds that tag items. That is
  the graph kinds, sequence, tree, mindmap and entities.
- Emitted as `<a href="…">` around each of the item's elements. This is in the default
  SVG too, not only with `--items`, because a link is content the author wrote.
- Allowed: `https://`, `http://`, relative paths and `#fragment`. Anything else, such
  as `javascript:` or `data:`, is refused when the document is checked, with a pointer
  to the field.
- `check_embedding_safety` allows these `href`s and nothing else.
- A linked item gets a pointer cursor and keeps its colours. In the text form, the URL
  follows the item's words.

### B. Stepping

- `enhance(svg, { step: true })` adds `next()`, `previous()` and `reset()` to the
  returned handle. Step k shows the edges with index below k and the nodes they touch
  at full opacity, and fades the rest. The order is the document order, read from the
  `edge:<n>` tags, so the document needs no new field.
- The playground gets "Step" and "Previous" buttons, and the arrow keys work when the
  drawing has focus. They appear for kinds whose order means something: sequence and
  gitgraph.
- Gitgraph gets item tags: a commit is a node, and a branch or merge line is an edge in
  commit order.

### Success criteria

- `default_svg_changes == 0` for every reference document without a `link`.
- Every `link` in a reference or test document comes out as an `<a>` around exactly
  that item's elements. A `javascript:` link is refused with its pointer.
  `check_embedding_safety` passes.
- Stepping through every sequence and gitgraph reference shows edge k at step k+1, and
  shows nothing from a later step. This is checked in Chromium.
- Pyodide parity holds.

## 4. Questions for the owner

1. **Scope.** Build A and B, and defer C (recommended)? Or A only, or all three?
2. **Where a link opens.** In the same tab (recommended: it's the reader's choice to
   open a new one), or always in a new tab?
