# EMBED: Plan

**Status**: draft, waiting for the owner. Follows the spec's recommendation (A + B). Each task
is one PR with a test-first gate. CI is green, and a review (CodeRabbit or self) comes
before each merge.

| Task | What | Depends on | Size |
|---|---|---|---|
| E1 | Python-Markdown extension `drawspec.markdown`: ` ```drawspec ` fences, options, errors with file/line/pointer; superfences hook; `[mkdocs]` extra | none | M |
| E2 | MkDocs plugin `drawspec` (entry point): site defaults, `on_error`, opt-in `interact: true` copies `interact.js` | E1 | M |
| E3 | `drawspec build [PATHS] [--check]`: `*.drawspec.json` → sibling standalone `.svg`, stale list on `--check` | none | M |
| E4 | Dark SVG: the PNG ink swap available to `standalone` SVG; `build --dark` writes `.dark.svg` | E3 | S |
| E5 | Composite Action (`action.yml`) + `.pre-commit-hooks.yaml`; CI job runs the Action on fixtures in both modes | E3, E4 | S |
| E6 | Docs: guide (MkDocs, GitHub, pre-commit, `<picture>` snippet), cli.md, README, AGENTS.md, llms.txt, CHANGELOG, browser.md phase 4 status; this repo's own diagrams built by the Action | E2, E5 | S |

E1 and E3 run in parallel. The stacked PRs merge in the order above.

## Gates (abridged)

- **E1**: `pytest tests/test_markdown_ext.py`. Every reference doc as a fence gives the same
  bytes as `render(..., profile="inline")`; a bad fence raises naming file, line, pointer.
- **E2**: a fixture MkDocs site builds with `mkdocs build --strict`; `on_error: warn` passes
  and logs; `interact: true` puts `interact.js` in the site.
- **E3**: `build` then `build --check` exits 0; touching a document makes `--check` exit 1
  and name it.
- **E4**: `.dark.svg` uses the dark ink and nothing else changes; default SVGs unchanged.
- **E5**: the CI job runs `uses: ./` in `check` and `write` modes and passes.

## Risks

- **mkdocs/markdown versions**: pin lower bounds only, test against the latest in CI.
- **Action release pinning**: the Action installs the PyPI version matching its tag; a tag
  before the PyPI upload would fail. `make tag` order must be upload, then tag.
- **Big pages**: many inline SVGs on one page; ids are content digests, so they stay unique
  per drawing, and identical drawings share identical (harmless) ids.
