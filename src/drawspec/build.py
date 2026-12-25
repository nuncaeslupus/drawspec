"""`drawspec build`: every `*.drawspec.json` in a tree, drawn to the `.svg` beside it.

For places that show a linked SVG and nothing else, such as a GitHub README: the
document is committed, its drawing next to it, and `--check` (in CI, the GitHub
Action or a pre-commit hook) fails when the two have drifted apart.

`diagram.drawspec.json` → `diagram.svg`, in the `standalone` profile, because an
`<img>` has no page ink to inherit. With `dark`, also `diagram.dark.svg`: the same
drawing with light ink, the way `render --format png --background dark` swaps it,
for `<picture><source media="(prefers-color-scheme: dark)">`.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from drawspec.errors import DocumentError, DrawspecError
from drawspec.export import DARK_INK
from drawspec.render import pinned, render_document
from drawspec.schema import load_document
from drawspec.theme import confined_theme, load_theme

__all__ = ["SUFFIX", "Outcome", "build", "documents", "drawings"]

SUFFIX = ".drawspec.json"

# Directories never searched: version control, environments, dependencies.
_SKIPPED = frozenset({"node_modules", "site", "__pycache__"})


@dataclass(frozen=True)
class Outcome:
    """What `build` did, or would do, for one document."""

    document: Path
    written: tuple[Path, ...] = ()  # written, or stale under check
    error: str = ""


def documents(paths: Iterable[str | Path]) -> Iterator[Path]:
    """Every `*.drawspec.json` named or under the directories named, sorted, once each."""
    found: set[Path] = set()
    for path in map(Path, paths):
        if path.is_dir():
            for root, dirs, files in os.walk(path):
                # Pruned in place, so skipped trees are never walked.
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in _SKIPPED]
                found.update(Path(root, f) for f in files if f.endswith(SUFFIX))
        else:
            found.add(path)
    yield from sorted(found)


def drawings(document: Path, theme: str | None = None, *, dark: bool = False) -> dict[Path, str]:
    """The SVG files one document becomes, by path. Raises what `render` raises."""
    stem = document.name[: -len(SUFFIX)]
    if not document.name.endswith(SUFFIX) or not stem:
        raise DocumentError(f"{document}: a built document is named <name>{SUFFIX}", ())
    parsed = pinned(load_document(document))
    named = theme if theme is not None else confined_theme(parsed.theme, document.parent)
    resolved = load_theme(named)
    # Appended, not with_suffix: flow.v1 and flow.v2 must not both become flow.svg.
    out = {document.with_name(f"{stem}.svg"): render_document(parsed, resolved, "standalone")}
    if dark:
        swapped = replace(resolved, canvas=replace(resolved.canvas, ink=DARK_INK))
        out[document.with_name(f"{stem}.dark.svg")] = render_document(parsed, swapped, "standalone")
    return out


def build(
    paths: Iterable[str | Path],
    theme: str | None = None,
    *,
    dark: bool = False,
    check: bool = False,
) -> list[Outcome]:
    """Draw every document under `paths`; with `check`, write nothing and report drift.

    A file is written only when its bytes change, so a build leaves an up-to-date
    tree untouched. Under `check`, `written` lists the files that are stale or missing.
    """
    outcomes = []
    for document in documents(paths):
        try:
            files = drawings(document, theme, dark=dark)
        except (DrawspecError, OSError, RecursionError) as error:
            outcomes.append(Outcome(document, error=str(error)))
            continue
        changed = tuple(
            path
            for path, svg in files.items()
            if not path.is_file() or path.read_bytes() != svg.encode("utf-8")
        )
        if not check:
            for path in changed:
                path.write_text(files[path], encoding="utf-8")
        outcomes.append(Outcome(document, changed))
    return outcomes
