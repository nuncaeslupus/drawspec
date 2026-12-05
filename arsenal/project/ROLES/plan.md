# ROLES: Plan

**Status**: approved 2026-12-05; follows the spec's recommendation (A + B). Each task is one PR with a
test-first gate. CI is green, and a review (CodeRabbit or self) comes before each merge.

| Task | What | Depends on | Size |
|---|---|---|---|
| R1 | `link` field: schema, checks (allowed schemes, pointer on refusal), docs/format.md | none | M |
| R2 | Emit `<a href>` per linked item. Embedding safety allows those hrefs only. Text form shows the URL | R1 | M |
| R3 | Tag gitgraph: commits as nodes, lines as edges in commit order | none | S |
| R4 | `interact.js` stepping: `next`, `previous`, `reset`, Chromium tests | none | M |
| R5 | Playground Step and Previous buttons, plus arrow keys, for sequence and gitgraph | R3, R4 | S |
| R6 | Docs: guide, AGENTS.md, llms.txt, CHANGELOG, proposal status, gallery example with links | R2, R5 | S |

R1, R3 and R4 can run in parallel. The stacked PRs merge in the order above.

## Gates (abridged)

- **R1**: `pytest tests/test_links.py`. A `javascript:` link is refused at `/nodes/0/link`.
- **R2**: every reference renders byte-identical to `main`. A linked fixture gets one
  `<a>` per element, and the safety check passes.
- **R3**: the `--items` tag test covers the gitgraph references.
- **R4/R5**: the Playwright scenarios for step k and for previous and reset pass. With
  stepping off, the result is unchanged.
