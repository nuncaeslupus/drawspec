# INTERACT: Specification

**Date**: 2026-12-04
**Source**: `docs/proposals/browser.md` § Phase 2 (outline accepted with the proposal, PR #230)
**Revision**: 1
**Status**: approved (2026-12-04, revision 1)
**Revision log**:
- r1: first draft of phase 2 (light interactivity on the drawn SVG)

## 1. Problem statement

The playground draws a document, but the drawing is a picture. A reader can't point at
a node and see what it connects to, and a long label cut to fit has no way to show its
full text. Phase 2 adds light, opt-in interactivity on top of the SVG drawspec already
emits, and leaves the drawing itself unchanged.

The blocker is in Python. The emitted SVG says nothing about which source item an
element came from. Primitives carry a `role` only, and there is no `<g>` per node and no
`data-` attribute. So a script can't tell "node T1 and its edges" from the other paths.

## 2. Systems & Impact

- `src/drawspec/scene.py`: `Primitive` gains an `item` field.
- `src/drawspec/emit.py`: writes item attributes when asked.
- Kind layouts: they set `item` on what they draw. The graph kinds come first, through
  `kinds/graph.py`.
- `render`, the CLI and `browser.handle` gain one opt-in switch.
- New: `docs/playground/interact.js`, a plain ES module with no build step, and a
  playground toggle.
- Unchanged by default: every existing SVG, byte for byte. Item attributes appear only
  when asked for, so the gallery, the hero and existing users' outputs don't move.

## 3. Options

1. **Infer items in JS from geometry.** Rejected: fragile, and it guesses where the format
   already knows.
2. **Wrap each item in a `<g>`.** Rejected for now: it reorders paint (a node's text would
   leave its layer), and that changes the drawing.
3. **Per-element `data-ds-*` attributes, opt-in (recommended).** Paint order is untouched,
   attributes are invisible, and the default output stays identical.

## 4. Recommendation

Option 3.

### Success criteria

- `default_svg_changes == 0`: every `docs/reference/*.json` renders byte-identical to
  `main` without the switch.
- With the switch, every node and edge of every flow, states and lanes reference
  document is tagged (`untagged_graph_items == 0`). The same holds for each further kind
  as it is tagged.
- Hovering or focusing a node highlights it and its incident edges and fades the rest.
  This is checked in Chromium by Playwright.
- The SVG with attributes still passes `check_embedding_safety` and the Pyodide parity
  check.

## 5. Contracts

**Python**: `render(doc, ..., items=False)`, `drawspec render --items`, and
`handle({..., "items": true})`.

**SVG**: on each element drawn for a source item:

```
data-ds-item="node:T1"                       # the node's id, as the document names it
data-ds-item="edge:3" data-ds-from="T1" data-ds-to="T2"
```

An edge's item id is its index in the document's `edges` array. That makes it unique
whatever characters node ids contain, and parallel edges need no suffix. Node ids are
already unique among nodes. A mindmap's branches have no ids, so its items are keyed by
the JSON pointer of the branch in the document (`node:/centre`, `node:/branches/0/branches/2`).
Attribute values are XML-escaped like any other. Elements that belong
to no item (frame, legend, title) carry nothing.

**JS**: in `docs/playground/interact.js`, `enhance(svgElement, {hover: true, focus: true})`
returns a `dispose()` function. Without the attributes it does nothing.

## 6. Risks & Validation

| Risk | L | I | Mitigation | Rollback |
|---|---|---|---|---|
| `item` leaks into the id digest and moves every id | M | H | `field(repr=False)`; default-output parity test | drop the field |
| 286 primitive sites: some kinds missed | H | L | per-kind tagging audit test; untagged kinds simply don't highlight | none needed |
| Attributes break embedding safety (CSP, sanitizers) | L | M | `data-` attributes only; the safety check runs on tagged output | omit the switch for that profile |
| Hover CSS fights theme colours | M | L | fade with `opacity` only, never recolour | — |

## 7. Questions for the owner

1. **Tooltips.** No node has a `description` field today, and adding one (e.g. `hint`)
   is a format change across kinds. Proposed: phase 2 shows the full text of an item
   whose label was shortened. A new field waits for phase 3, where meaning-level
   interaction is designed anyway.
2. **Light/dark.** Proposed: out of phase 2. The playground already themes its own page,
   and adapting theme accents needs a theme-level design of its own.
3. **Which kinds after the graph kinds.** Proposed: sequence, tree, mindmap and entities
   next. The rest follow on request.
