# INTERACT: Context

Phase 2 of `docs/proposals/browser.md`: light, opt-in interactivity on the emitted SVG.
Python adds `Primitive.item` (`repr=False`, so ids don't move) and `data-ds-*` attributes
behind `items=True` / `--items`. Default output must stay byte-identical. JS is
`docs/playground/interact.js`, plain ES module. Graph kinds first (`kinds/graph.py`).
Contracts: `arsenal/project/INTERACT/spec.md` § 5. Cloud sandbox: see BROWSER/context.md
for the Pyodide/jsDelivr workaround.
