"""Write `docs/playground/examples.json`, the playground's kind picker data.

The playground (`docs/playground/index.html`) cannot import Python before the
runtime has booted, so it reads the minimal document of each kind and the bundled
theme names from this static file instead. Each kind also carries `samples`, one
value per field path (`balloons[].type`) taken from the kind's minimal document
and then from its reference examples (docs/reference/), for the cheat sheet.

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
REFERENCE = ROOT / "docs" / "reference"
SAMPLE_LIMIT = 400  # characters of JSON; a longer value is cut to its first item, or left out


def _short(value: Any) -> Any | None:
    """The value as the cheat sheet shows it: whole when it fits; a long array cut
    to its first two items (a pair, such as `between`, stays valid), then to one;
    otherwise None, and the field shows no example."""
    candidates = [value]
    if isinstance(value, list):
        candidates += [value[:2], value[:1]]
    for candidate in candidates:
        if len(json.dumps(candidate, ensure_ascii=False)) <= SAMPLE_LIMIT:
            return candidate
    return None


def _collect(node: dict[str, Any], prefix: str, out: dict[str, Any]) -> None:
    """First value seen for each field path: `name`, `items[].name`, `a.b`."""
    for name, value in node.items():
        path = f"{prefix}{name}"
        if path not in out:
            short = _short(value)
            if short is not None:
                out[path] = short
        if isinstance(value, dict):
            _collect(value, f"{path}.", out)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    _collect(item, f"{path}[].", out)


def samples(kind: str, document: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    _collect(document, "", out)
    for path in sorted(REFERENCE.glob(f"{kind}-*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("kind") == kind:
            _collect(doc, "", out)
    return out


def build() -> str:
    themes = sorted(path.stem for path in THEMES.glob("*.toml"))
    data: dict[str, Any] = {
        "kinds": [
            {
                "kind": kind,
                "purpose": PURPOSE.get(kind, ""),
                "document": dict(document),
                "samples": samples(kind, dict(document)),
            }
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
