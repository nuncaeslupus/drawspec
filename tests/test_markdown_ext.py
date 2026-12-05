"""The Markdown extension and the MkDocs plugin draw fences exactly as `render` does."""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

markdown = pytest.importorskip("markdown")

from drawspec.markdown import FenceError, render_fence  # noqa: E402
from drawspec.render import render  # noqa: E402

REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "reference"
# Theme files sit beside the documents; only documents are fence material.
DOCUMENTS = sorted(
    path for path in REFERENCE.glob("*.json") if "kind" in json.loads(path.read_text("utf-8"))
)
SMALL = {
    "version": 1,
    "kind": "flow",
    "nodes": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
    "edges": [{"from": "a", "to": "b"}],
}


def _page(document: object, info: str = "") -> str:
    body = json.dumps(document, indent=2)
    return f"Intro.\n\n```drawspec {info}\n{body}\n```\n\nAfter.\n"


def _svg(html: str) -> str:
    found = re.search(r'<div class="drawspec">(<svg.*?</svg>)\s*</div>', html, re.S)
    assert found, html[:300]
    return found[1]


@pytest.mark.parametrize("path", DOCUMENTS, ids=lambda path: path.stem)
def test_fence_is_render_byte_for_byte(path: Path) -> None:
    document = json.loads(path.read_text("utf-8"))
    html = markdown.markdown(_page(document), extensions=["drawspec.markdown"])
    assert _svg(html) == render(document, None, "inline")


def test_options_and_defaults() -> None:
    tagged = markdown.markdown(_page(SMALL, "items"), extensions=["drawspec.markdown"])
    assert "data-ds-item" in tagged
    themed = markdown.markdown(_page(SMALL, "theme=blueprint"), extensions=["drawspec.markdown"])
    assert _svg(themed) == render(SMALL, "blueprint", "inline")
    default = markdown.markdown(
        _page(SMALL),
        extensions=["drawspec.markdown"],
        extension_configs={"drawspec.markdown": {"items": True}},
    )
    assert "data-ds-item" in default


def test_other_fences_and_text_untouched() -> None:
    text = "```python\nprint(1)\n```\n\nPlain *text*.\n"
    assert markdown.markdown(text, extensions=["drawspec.markdown", "fenced_code"]) == (
        markdown.markdown(text, extensions=["fenced_code"])
    )


def test_quoted_fence_is_left_alone() -> None:
    quoted = "````markdown\n" + _page(SMALL) + "````\n"
    html = markdown.markdown(quoted, extensions=["drawspec.markdown", "fenced_code"])
    assert "<svg" not in html and "```drawspec" in html


def test_bad_fence_names_line_and_pointer() -> None:
    page = _page({"kind": "flow", "nodes": [{"label": "no id"}]})
    with pytest.raises(FenceError, match=r"^page\.md:3: .*/nodes/0"):
        markdown.markdown(
            page,
            extensions=["drawspec.markdown"],
            extension_configs={"drawspec.markdown": {"source": "page.md"}},
        )
    with pytest.raises(FenceError, match="not JSON"):
        render_fence("{nope")
    with pytest.raises(FenceError, match="unknown fence option"):
        render_fence(json.dumps(SMALL), "colour=red")


def test_warn_draws_the_message(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="drawspec.markdown"):
        html = markdown.markdown(
            _page({"kind": "nope"}),
            extensions=["drawspec.markdown"],
            extension_configs={"drawspec.markdown": {"on_error": "warn"}},
        )
    assert '<pre class="drawspec-error">' in html
    assert "After." in html
    assert caplog.records


def test_superfences_nested_fence() -> None:
    pytest.importorskip("pymdownx")
    from drawspec.markdown import fence, validator

    text = (
        '- item\n\n    ```drawspec items="true"\n'
        + textwrap.indent(json.dumps(SMALL), "    ")
        + "\n    ```\n"
    )
    html = markdown.markdown(
        text,
        extensions=["pymdownx.superfences"],
        extension_configs={
            "pymdownx.superfences": {
                "custom_fences": [
                    {
                        "name": "drawspec",
                        "class": "drawspec",
                        "format": fence,
                        "validator": validator,
                    }
                ]
            }
        },
    )
    assert _svg(html) == render(SMALL, None, "inline", items=True)


def _nested(info: str, document: object = SMALL, **config: object) -> str:
    from drawspec.markdown import fence, validator

    body = textwrap.indent(json.dumps(document), "    ")
    text = f"- item\n\n    ```drawspec {info}\n{body}\n    ```\n"
    extensions: list[object] = ["pymdownx.superfences"]
    if config:
        extensions.append("drawspec.markdown")
    return str(
        markdown.markdown(
            text,
            extensions=extensions,
            extension_configs={
                "drawspec.markdown": config,
                "pymdownx.superfences": {
                    "custom_fences": [
                        {
                            "name": "drawspec",
                            "class": "drawspec",
                            "format": fence,
                            "validator": validator,
                        }
                    ]
                },
            },
        )
    )


def test_superfences_defaults_bare_items_and_refusals() -> None:
    pytest.importorskip("pymdownx")
    from pymdownx.superfences import SuperFencesException

    assert _svg(_nested("", theme="blueprint", items=True)) == render(
        SMALL, "blueprint", "inline", items=True
    )
    assert "data-ds-item" in _nested("items")
    with pytest.raises(SuperFencesException, match="unknown drawspec fence option"):
        _nested('colour="red"')
    with pytest.raises(SuperFencesException, match="nope"):
        _nested("", {"version": 1, "kind": "nope"})


def test_inline_code_span_is_not_a_fence() -> None:
    page = "Use ```a``` inline.\n\n" + _page(SMALL)
    assert "<svg" in markdown.markdown(page, extensions=["drawspec.markdown"])


def _site(tmp_path: Path, plugin: str, page: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.md").write_text(page, encoding="utf-8")
    (tmp_path / "mkdocs.yml").write_text(
        f"site_name: fixture\nplugins:\n  - drawspec:\n{textwrap.indent(plugin, '      ')}\n",
        encoding="utf-8",
    )
    return subprocess.run(
        [sys.executable, "-m", "mkdocs", "build", "--strict", "-q"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )


def test_mkdocs_site_builds(tmp_path: Path) -> None:
    pytest.importorskip("mkdocs")
    built = _site(tmp_path, "interact: true", _page(SMALL))
    assert built.returncode == 0, built.stderr
    html = (tmp_path / "site" / "index.html").read_text("utf-8")
    assert _svg(html) == render(SMALL, None, "inline", items=True)
    assert (tmp_path / "site" / "assets" / "drawspec" / "interact.js").is_file()
    assert 'src="assets/drawspec/init.js"' in html and 'type="module"' in html


def test_mkdocs_items_off_by_default(tmp_path: Path) -> None:
    pytest.importorskip("mkdocs")
    built = _site(tmp_path, "on_error: raise", _page(SMALL))
    assert built.returncode == 0, built.stderr
    html = (tmp_path / "site" / "index.html").read_text("utf-8")
    assert _svg(html) == render(SMALL, None, "inline")
    assert "init.js" not in html


def test_mkdocs_bad_fence_fails_naming_page(tmp_path: Path) -> None:
    pytest.importorskip("mkdocs")
    page = "---\ntitle: x\n---\n\n" + _page({"kind": "nope"})
    built = _site(tmp_path, "on_error: raise", page)
    assert built.returncode != 0
    assert "index.md:7" in built.stderr
