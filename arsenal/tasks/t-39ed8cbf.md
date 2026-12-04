---
id: t-39ed8cbf
title: "T6: docs upkeep for interactivity"
label: "interactivity docs"
priority: 10
deps: [t-a782a0be, t-c09facc9]
workspace: INTERACT
---

T6 in `arsenal/project/INTERACT/plan.md`. Contracts: `arsenal/project/INTERACT/spec.md` § 5.

## Acceptance gate

```bash
uv run drawspec render --help | grep -q -- '--items'
for f in docs/guide.md AGENTS.md llms.txt CHANGELOG.md; do grep -q -- '--items' "$f" || { echo "missing: $f"; exit 1; }; done
grep -qi 'off by default' docs/guide.md && grep -q 'enhance(' docs/guide.md
grep -q '^Status: \*\*built' docs/proposals/browser.md   # phase 2 marked built; accuracy is checked in the PR review
```
