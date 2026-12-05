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
uv run drawspec render --help | grep -q -- '--items' || { echo "render --help lacks --items"; exit 1; }
for f in docs/guide.md AGENTS.md llms.txt CHANGELOG.md; do grep -q -- '--items' "$f" || { echo "missing: $f"; exit 1; }; done
grep -qi 'off by default' docs/guide.md || { echo "guide: opt-in default not stated"; exit 1; }
grep -q 'enhance(' docs/guide.md || { echo "guide: enhance() not shown"; exit 1; }
grep -Eq '^## Phase 2 .*\(built' docs/proposals/browser.md || { echo "proposal: phase 2 not marked built"; exit 1; }   # accuracy is checked in the PR review
```
