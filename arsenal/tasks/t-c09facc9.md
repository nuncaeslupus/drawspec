---
id: t-c09facc9
title: "T5: tag sequence, tree, mindmap, entities"
label: "tag four kinds"
priority: 5
deps: [t-2d91ce5b]
workspace: INTERACT
---

T5 in `arsenal/project/INTERACT/plan.md`. Contracts: `arsenal/project/INTERACT/spec.md` § 5.

## Acceptance gate

```bash
uv run pytest -q 'tests/test_items.py::test_kind_references_tag_every_item[sequence]' 'tests/test_items.py::test_kind_references_tag_every_item[tree]' 'tests/test_items.py::test_kind_references_tag_every_item[mindmap]' 'tests/test_items.py::test_kind_references_tag_every_item[entities]'
```
