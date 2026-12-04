---
id: t-a782a0be
title: "T4: playground interactive toggle"
label: "playground toggle"
priority: 10
deps: [t-2d91ce5b, t-6f391d72]
workspace: INTERACT
---

T4 in `arsenal/project/INTERACT/plan.md`. Contracts: `arsenal/project/INTERACT/spec.md` § 5.

## Acceptance gate

```bash
DRAWSPEC_REQUIRE_BROWSER=1 uv run pytest -q tests/test_playground.py::test_page_hover_highlights_flow_node tests/test_playground.py::test_page_toggle_off_removes_highlight tests/test_playground.py::test_page_shortened_label_shows_full_text
```
