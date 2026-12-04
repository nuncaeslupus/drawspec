# Plan: drawspec in the browser, phase 2 (light interactivity)

**Date**: 2026-12-04
**Specification**: `arsenal/project/INTERACT/spec.md`
**Author**: drawspec
**Revision**: 1
**Status**: approved (2026-12-04, revision 1)
**Revision log**:
- r1: first draft

---

## Technical solution

### Architecture overview

A layout sets `item` on each primitive it draws for a source node or edge. When asked
with `items=True`, the emitter writes `data-ds-item` (plus `data-ds-from` and
`data-ds-to` on edges) on that element. In the page, `interact.js` indexes the elements
by item. On hover or focus it adds a class to the item and its incident edges, and fades
everything else with CSS opacity.

### State changes

| Service | Database | Change | Description |
|---------|----------|--------|-------------|
| Python package | — | UPDATE | `Primitive.item` (`repr=False`); emitter attributes behind `items=True` |
| Python package | — | UPDATE | `render`, CLI `--items`, `browser.handle` `"items"` |
| Kind layouts | — | UPDATE | graph kinds (flow, states, lanes), then sequence, tree, mindmap, entities |
| Pages site | — | CREATE | `docs/playground/interact.js`; playground toggle |

### Out of scope

- A tooltip or description field (owner question 1), light/dark theme adaptation
  (question 2), and kinds beyond the eight listed (question 3).
- Phases 3 and 4 of the proposal.

---

## Implementation tasks

| T# | Description | Service | Size | Depends | Gate | Tests |
|----|-------------|---------|------|---------|------|-------|
| T1 | `Primitive.item` (`repr=False`); emitter writes `data-ds-item`/`-from`/`-to` when `items=True`; `render`, CLI `--items`, `handle` `"items"` | `scene.py`, `emit.py`, `render.py`, `cli.py`, `browser.py` | S | — | `test_failures == 0` | `test_item_attributes_only_when_asked`, `test_default_svg_unchanged_by_item_field`, `test_handle_items_flag` in `tests/test_items.py` |
| T2 | Tag the graph kinds: nodes, edges, edge labels in `kinds/graph.py` (flow, states, lanes) | `kinds/graph.py`, `kinds/lanes.py` | M | T1 | `untagged_graph_items == 0` | `test_graph_references_tag_every_node_and_edge` (all flow/states/lanes references) |
| T3 | `interact.js`: `enhance(svg)` hover and focus highlight of an item and its incident edges, fade the rest, `dispose()`; nodes get `tabindex` when enhanced | `docs/playground/interact.js` | M | T1 | `test_failures == 0` | `test_enhance_highlights_node_and_edges`, `test_enhance_noop_without_attributes` in `tests/test_playground.py` (Playwright) |
| T4 | Playground: render with `items`, an "Interactive" toggle that calls `enhance`; shortened labels show their full text on hover | `docs/playground/` | S | T2, T3 | `test_failures == 0` | `test_page_hover_highlights_flow_node`, `test_page_toggle_off_removes_highlight`, `test_page_shortened_label_shows_full_text` |
| T5 | Tag sequence, tree, mindmap, entities | `kinds/sequence.py`, `kinds/mindmap.py`, `kinds/entities.py`, tree | M | T2 | `untagged_items == 0` for those kinds | `test_kind_references_tag_every_item[kind]` for sequence, tree, mindmap, entities |
| T6 | Upkeep: `docs/guide.md` (`--items`, `interact.js`), `docs/format.md` if it lists render options, `docs/cli.md` via `make docs`, `AGENTS.md`, `llms.txt`, `CHANGELOG.md`, proposal phase 2 marked built | docs | S | T4, T5 | `stale_doc_mentions == 0` | grep for `--items` / `interact.js` in each listed file |

**Merge order**: T1, then T2 and T3 (parallel), then T4 and T5, then T6
**Branch pattern**: `claude/interact-T<N>-description` from the default branch

### Dependency graph

```drawspec
{"version": 1, "kind": "flow", "title": "Task dependencies",
 "nodes": [
  {"id": "T1", "text": "T1\nitem field + data-ds-* attributes"},
  {"id": "T2", "text": "T2\ntag graph kinds"},
  {"id": "T3", "text": "T3\ninteract.js enhance()"},
  {"id": "T4", "text": "T4\nplayground toggle"},
  {"id": "T5", "text": "T5\ntag four more kinds"},
  {"id": "T6", "text": "T6\ndocs upkeep"}
 ],
 "edges": [
  {"from": "T1", "to": "T2"}, {"from": "T1", "to": "T3"},
  {"from": "T2", "to": "T4"}, {"from": "T3", "to": "T4"},
  {"from": "T2", "to": "T5"},
  {"from": "T4", "to": "T6"}, {"from": "T5", "to": "T6"}
 ]}
```

## Evidence log

| T# | Gate | Measured | Command | SHA | Env | Date |
|----|------|----------|---------|-----|-----|------|

---

## Sign-off

- [x] Spec and plan approved by the owner (2026-12-04)
- [ ] Ready for execution
