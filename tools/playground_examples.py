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
SAMPLE_LIMIT = 400  # characters of JSON; a longer value is cut, or left out
SCHEMA = json.loads((ROOT / "schema" / "drawspec-v1.schema.json").read_text(encoding="utf-8"))


def _deref(node: Any) -> dict[str, Any]:
    while isinstance(node, dict) and "$ref" in node:
        node = SCHEMA["$defs"][node["$ref"].removeprefix("#/$defs/")]
    return node if isinstance(node, dict) else {}


def _min_items(kind: str, path: str) -> int:
    """The schema's `minItems` for a field path (`couples[].between`), or 1."""
    node: Any = next(
        (b for b in SCHEMA["oneOf"] if kind in b["properties"]["kind"].get("enum", [])), {}
    )
    for segment in path.split("."):
        node = _deref(_deref(node).get("properties", {}).get(segment.removesuffix("[]")))
        if segment.endswith("[]"):
            node = _deref(node.get("items"))
    return max(int(_deref(node).get("minItems", 1)), 1)


def _short(value: Any, least: int) -> Any | None:
    """The value as the cheat sheet shows it: whole when it fits; a long array cut
    to the fewest items its field accepts (`least`, so a pair stays a pair);
    otherwise None, and the field shows no example."""
    candidates = [value]
    if isinstance(value, list) and len(value) > least:
        candidates.append(value[:least])
    for candidate in candidates:
        if len(json.dumps(candidate, ensure_ascii=False)) <= SAMPLE_LIMIT:
            return candidate
    return None


def _collect(kind: str, node: dict[str, Any], prefix: str, out: dict[str, Any]) -> None:
    """First value seen for each field path: `name`, `items[].name`, `a.b`."""
    for name, value in node.items():
        path = f"{prefix}{name}"
        if path not in out:
            short = _short(value, _min_items(kind, path) if isinstance(value, list) else 1)
            if short is not None:
                out[path] = short
        if isinstance(value, dict):
            _collect(kind, value, f"{path}.", out)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    _collect(kind, item, f"{path}[].", out)


def samples(kind: str, document: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    _collect(kind, document, "", out)
    for path in sorted(REFERENCE.glob(f"{kind}-*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("kind") == kind:
            _collect(kind, doc, "", out)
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
