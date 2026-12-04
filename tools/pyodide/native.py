"""Render every reference document with `drawspec.browser.handle` in CPython.

Usage: native.py <out.json>. Writes {document name: response JSON text}. Run from the
repository root so a relative theme path resolves exactly as it does under Pyodide.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from drawspec.browser import handle

REFERENCE = Path("docs/reference")


def main(out: str) -> None:
    responses = {
        path.name: handle(
            json.dumps({"document": path.read_text(encoding="utf-8"), "output": "svg"})
        )
        for path in sorted(REFERENCE.glob("*.json"))
    }
    Path(out).write_text(json.dumps(responses, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
