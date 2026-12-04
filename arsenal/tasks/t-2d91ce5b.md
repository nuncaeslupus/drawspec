---
id: t-2d91ce5b
title: "T2: tag the graph kinds"
label: "tag graph kinds"
priority: 5
deps: [t-928785d8]
workspace: INTERACT
---

T2 in `arsenal/project/INTERACT/plan.md`. Contracts: `arsenal/project/INTERACT/spec.md` § 5.

## Acceptance gate

```bash
uv run pytest tests/test_items.py -q -k graph
```
