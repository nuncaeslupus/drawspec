#!/usr/bin/env bash
# Draws the pictures demo/board.yaml shows, with this repo's own drawspec, into demo/build/.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p demo/build
cp docs/logo.svg demo/build/logo.svg

# The same diagram in the three themes the board shows.
draw() { uv run --no-dev --extra png drawspec render demo/src/nightly.json --width 380 --scale 2 "$@"; }
draw -o demo/build/theme-default.png
draw --theme blueprint -o demo/build/theme-blueprint.png
draw --theme demo/src/sketch.toml --seed 7 -o demo/build/theme-sketch.png

# The board quotes this error: stop if drawspec no longer says it.
error="$(uv run --no-dev drawspec validate demo/src/mistake.json 2>&1 || true)"
want="/nodes/2/x: 'x' is not a field an author may write: coordinates are the tool's output, never its input."
if [[ "$error" != *"$want"* ]]; then
  printf 'demo/board.yaml quotes an error drawspec no longer gives. It now says:\n%s\n' "$error" >&2
  exit 1
fi

# How many kinds there are, for the board's {{kinds}}.
uv run --no-dev python -c 'import json; from drawspec.schema import KINDS; print(json.dumps({"kinds": str(len(KINDS))}))' \
  > demo/build/facts.json

# Specs the board draws by itself, one step at a time.
for name in sankey-energy cycle-review tree-decisions; do
  cp "docs/reference/$name.json" "demo/build/$name.json"
done

for name in gantt-migration sankey-energy sequence-checkout entities-orders mindmap-offsite \
  gitgraph-gitflow; do
  cp "docs/gallery/$name.svg" "demo/build/$name.svg"
done
