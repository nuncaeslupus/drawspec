---
id: t-bb0aa16e
title: "R3: tag gitgraph items"
label: "gitgraph items"
priority: 10
deps: []
workspace: ROLES
---

R3 in `arsenal/project/ROLES/plan.md`. Contracts: `arsenal/project/ROLES/spec.md` § 3.

## Acceptance gate

```bash
uv run pytest -q tests/test_items.py -k gitgraph
```
