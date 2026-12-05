"""Write `docs/playground/examples.json`, the playground's kind picker data.

The playground (`docs/playground/index.html`) cannot import Python before the
runtime has booted, so it reads the minimal document of each kind and the bundled
theme names from this static file instead.

    uv run python tools/playground_examples.py            # write the file
    uv run python tools/playground_examples.py --check    # exit 1 if it is stale
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from drawspec.examples import EXAMPLES, PURPOSE
from drawspec.theme import load_theme

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "docs" / "playground" / "examples.json"
THEMES = ROOT / "src" / "drawspec" / "themes"


def build() -> str:
    themes = sorted(path.stem for path in THEMES.glob("*.toml"))
    data: dict[str, Any] = {
        "kinds": [
            {"kind": kind, "purpose": PURPOSE.get(kind, ""), "document": dict(document)}
            for kind, document in EXAMPLES.items()
        ],
        "themes": themes,
        # Themes that draw a sheet of their own: the playground shows them as the
        # exported file (`standalone`), since inline drawings ignore the sheet.
        "sheets": [name for name in themes if load_theme(name).canvas.sheet],
    }
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the file is out of date")
    args = parser.parse_args(argv)
    text = build()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != text:
            print(f"{OUTPUT.relative_to(ROOT)} is stale: run tools/playground_examples.py")
            return 1
        return 0
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(ROOT)} ({len(EXAMPLES)} kinds)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
