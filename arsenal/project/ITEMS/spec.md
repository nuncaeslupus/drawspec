# ITEMS: Specification

**Date**: 2026-12-06
**Source**: owner's ask (2026-12-06): interactivity for the remaining kinds, and collapsing a `decision`'s branches (deferred in `arsenal/project/ROLES/spec.md`, option C)
**Revision**: 1
**Status**: approved as proposed (2026-12-06, revision 1)
**Revision log**:
- r1: first draft

## 1. Problem statement

17 of 48 kinds write `data-ds-item` tags (`--items`), so `interact.js` lights an item and
its neighbours on hover, and the playground steps `sequence`, `gitgraph` and `cycle`.
The other 30 draw as static pictures; `neuralnet` stays static by the owner's decision
(changed 2026-12-27: it is tagged too, so reelspec can reveal its layers; guide, "Highlighting items").
The owner wants each kind's item agreed before anything is built (2026-12-05).

Separately, the ROLES spec deferred collapsing a `decision`'s branches: hiding a branch in
a laid-out SVG leaves a hole, so it needs a re-render.

## 2. Rules every kind follows

- An item is a thing the reader points at and the document names: one array entry.
  Axes, headers, legends, ticks and gridlines are never items.
- Key: `<what>:<id>` when the entry has an `id` (or a `name`/`path`), else
  `<what>:<index>`. Nested entries join indexes with dots (`cause:2.1`). An id that
  spells another entry's index (`"id": "2"`) shares its key; keys only steer
  highlighting, so the two light together, and validation does not refuse it.
- Neighbours (lit with the item on hover, everything else faded) are only relations
  the document states: a group and its members, an edge and its ends, a brace and what
  it spans, a reference and its target. A kind with none lights the item alone.
- `link` (https, http, relative, `#fragment`; same tab) goes on the entries marked ★,
  where a reader would want to go somewhere. `files` has a `link` field already, but it
  is a symlink's target, not an address, so it gets no ★.
- No new kind-specific behaviour in `interact.js`: everything above is data on the SVG.

## 3. Per kind

| Kind | Items (key) | Neighbours | link ★ |
|---|---|---|---|
| stack, columns | `item` | none | ★ |
| timeline | `item`, `span` | a span lights the items inside its range | ★ item |
| matrix | `cell`, `edge` | an edge lights its two cells; a cell its edges | ★ cell |
| pyramid | `level` | none | ★ |
| rings | `ring` | none | ★ |
| funnel | `stage` | none | ★ |
| pie | `part` | none | |
| waterfall | `bar` | none | |
| treemap | `part`, `group` | a group lights its parts | |
| sunburst | `node` (dotted path, `node:0.2.1`) | parent and children | ★ |
| chart | `series`, `point` (`point:<series>.<i>`) | a point lights its series | |
| quadrant, scatter | `position` | none | ★ |
| curve | `curve`, `span` | none | |
| files | `entry` (`entry:<path>`) | its parent folders | |
| gantt | `task`, `group`, `edge`, `mark` | a group lights its members; an edge its two tasks; a task its edges | ★ task |
| board | `card`, `column` | a column lights its cards | ★ card |
| fishbone | `category`, `cause` (`cause:2.1`) | a category lights its causes; a cause its category | ★ cause |
| venn | `set`, `region` | a region lights the sets it is in; a set its regions | |
| journey | `stage` | none | ★ |
| numberline | `point`, `range` | none | |
| barmodel | `bar`, `part`, `brace` | a bar lights its parts; a brace what it spans | |
| meter | `meter` | none | ★ |
| rag | `row` | none | ★ |
| clock | `clock` | none | |
| packet | `field` | none | ★ |
| timing | `signal`, `interval`, `marker` | an interval lights its signal | |
| railroad | `rule` (`rule:<name>`) | the rules it refers to | ★ |
| coverage | `cell` | none | ★ |
| floorplan | `room`, `door` | a door lights its two rooms; a room its doors | |
| waves | `wave`, `relation` | none | |
| distribution | `curve`, `region`, `mark` | none | |
| vertices | vertices as nodes, edges, `group` | the graph's own | |
| contour | `levels`, `minimum`, `path`, `step` | none | |
| array | `row`, `mark`, arrows as edges | an arrow its two rows | |
| transform | panels as nodes, arrows as edges | the graph's own | |
| mesh | `fixed`, `column`, `outline`, `load`, `key` | none | |
| walk | `spread`, `mean`, `path` | none | |

Text output (`--format text`) prints `<url>` after a linked entry's words, as the
graph kinds already do.

### Stepping

The playground already steps `sequence`, `gitgraph` and `cycle`. Add `timeline` (entry
by entry, in `at` order, entries without `at` in document order) and `journey` (stage by
stage, in document order): both read in order. Nothing
else steps.

## 4. Collapsing a `decision`'s branches

Only where Python runs: the playground and pages using `drawspec.js`. A static SVG,
MkDocs or GitHub page stays a complete drawing.

- In the playground a `flow` node with role `decision` (also `lanes`) shows a toggle on
  each outgoing branch. Collapsing a branch removes the nodes reachable only through it
  and draws one `…` stub with the branch's label in their place; the document is
  re-rendered (about 34 ms), not hidden in place.
- Nodes still reachable another way stay. Expanding a branch restores that branch
  only; any other collapsed branch stays collapsed.
- The share link records the collapsed branches.
- Library: `collapse(document, branches) -> document`, a pure function, tested on the
  reference documents (every result validates).

## 5. Out of scope

- `neuralnet` (stays static); tooltips; light/dark controls (as in phase 2).
- remark/Docusaurus plugins and the 0.5.0 release (the owner left them out).

## 6. Acceptance

- `audit` style test: for every kind but `neuralnet`, every item kind in §3 appears in
  its reference SVG with `--items`, and a plain render is byte-for-byte unchanged.
- Each neighbour rule has a test on a reference document.
- `link` validates (scheme list) on every ★ field and draws `<a href>`.
- Playground driver: timeline and journey step; a collapsed branch re-renders and the
  share link restores it.
- Docs: format.md, guide, AGENTS.md, llms.txt, CHANGELOG, README status, schema.

## 7. Delivery

Stacked PRs, about five: (1) list kinds (stack to rag), (2) structured kinds (matrix,
gantt, board, fishbone, venn, treemap, sunburst, barmodel, timing, railroad, files),
(3) the rest and `link` fields, (4) stepping, (5) collapse.
