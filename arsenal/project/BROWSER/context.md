# BROWSER: Context

Phase 1 of `docs/proposals/browser.md`: drawspec, unchanged, running in the browser under
Pyodide (CDN, pinned), plus a live playground on GitHub Pages. Python adds one module,
`drawspec/browser.py` (`handle(request_json) -> response_json`); no kind, schema or layout
change. JS lives in `docs/playground/` with no build step and no framework. The Node harness
in `tools/pyodide/` proves byte-identical SVG against native for every reference document.
The playground runs the wheel built from `main`; Pages deploys from a workflow. Contracts:
`arsenal/project/BROWSER/spec.md` § 5. In the cloud sandbox jsDelivr's `/pyodide/` path is
blocked: point the harness at the npm `pyodide` package and a `fonttools` wheel from PyPI.
