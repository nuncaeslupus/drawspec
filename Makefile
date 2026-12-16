ARSENAL_REPO    ?= https://github.com/nuncaeslupus/claude-arsenal.git
ARSENAL_REF     ?= v0.23.1
ARSENAL_PLUGINS ?= all

.PHONY: help sync build lint format test schema docs gallery readme hero compare clean update-skills pyodide-check playground editor demo

help:  ## list targets
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

sync:  ## install the project and its dev dependencies
	uv sync --all-extras

build:  ## build the wheel and sdist
	uv build

lint:  ## ruff check + format check + strict mypy
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy .

format:  ## ruff format + autofix
	uv run ruff format .
	uv run ruff check --fix .

test:  ## run the test suite
	uv run pytest -n auto

schema:  ## regenerate the published JSON Schema from the field tables
	uv run python -m drawspec.schema

docs:  ## regenerate the format, CLI and theme references from the code
	uv run python tools/docs.py

gallery:  ## render every reference document to docs/gallery and open the page
	uv run python tools/gallery.py

readme:  ## redraw the README's example images, docs/readme, one PNG per GitHub theme
	uv run --extra png python tools/readme.py

hero:  ## redraw the README banner, docs/hero.svg and docs/hero.png
	uv run --extra png python tools/hero.py

compare:  ## render the corpus redraws beside their originals
	uv run python tools/compare.py

pyodide-check:  ## render every reference document under Pyodide and compare with CPython
	mkdir -p build/pyodide
	rm -f build/pyodide/*.whl
	uv build --wheel --out-dir build/pyodide
	uv run python tools/pyodide/native.py build/pyodide/native.json
	cd tools/pyodide && npm ci --no-audit --no-fund
	node tools/pyodide/parity.mjs build/pyodide/*.whl build/pyodide/native.json

editor:  ## rebuild docs/playground/codemirror.js, the vendored editor, from tools/editor (needs Node)
	cd tools/editor && npm ci --silent && npx esbuild entry.js --bundle --minify --format=esm --legal-comments=none \
		--banner:js="// CodeMirror 6, copyright (C) 2018-2021 Marijn Haverbeke and others, MIT licence (https://codemirror.net). Bundled by make editor from tools/editor/package-lock.json." \
		--outfile=../../docs/playground/codemirror.js

playground:  ## build the wheel and examples.json into docs/playground/ (the wheel is gitignored)
	rm -rf build/playground
	uv build --wheel --out-dir build/playground
	cp build/playground/*.whl docs/playground/drawspec.whl
	uv run python tools/playground_examples.py

clean:  ## remove build and tool caches
	rm -rf dist build .mypy_cache .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -exec rm -rf {} +

update-skills:  ## vendor claude-arsenal skills into .claude/skills (for CC web)
	@tmp=$$(mktemp -d); trap 'rm -rf $$tmp' EXIT; \
	git clone --depth 1 --branch $(ARSENAL_REF) $(ARSENAL_REPO) $$tmp >/dev/null 2>&1 && \
	bash $$tmp/scripts/vendor-skills.sh --src $$tmp --dest .claude/skills --plugins $(ARSENAL_PLUGINS)

demo:  ## render the README promo video, demo/demo.gif + demo/demo.mp4 (needs node, playwright, ffmpeg)
	uv sync --quiet
	mkdir -p demo/build
	.venv/bin/drawspec render demo/promo/pipeline.json -o demo/build/pipeline.svg
	.venv/bin/drawspec render demo/promo/breaker.json -o demo/build/breaker.svg
	.venv/bin/drawspec render demo/promo/breaker.json --profile standalone -o demo/build/breaker-plain.svg
	.venv/bin/drawspec render demo/promo/breaker.json --profile standalone --theme blueprint -o demo/build/breaker-blueprint.svg
	for b in acme nova; do \
	  .venv/bin/drawspec theme from demo/promo/$$b.css -o demo/build/$$b.toml 2>/dev/null; \
	  .venv/bin/drawspec render demo/promo/breaker.json --profile standalone --theme demo/build/$$b.toml -o demo/build/breaker-$$b.svg; \
	done
	.venv/bin/drawspec render docs/reference/sequence-terminal.json --format text -o demo/build/sequence.txt
	n=$$(.venv/bin/drawspec kinds | wc -l); \
	node demo/promo.cjs demo/storyboard.json --out demo/demo --gif-width 720 --gif-fps 8 \
	  --var kinds=$$n --var kinds_more=$$((n - 6)) --var kinds_outro=$$((n - 5))
