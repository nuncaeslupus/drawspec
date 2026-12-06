"""The Sphinx extension and the pandoc filter draw blocks exactly as `render` does."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from drawspec.fence import FenceError
from drawspec.pandoc import filter_document
from drawspec.pandoc import main as pandoc_main
from drawspec.render import render

SMALL = {
    "version": 1,
    "kind": "flow",
    "nodes": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
    "edges": [{"from": "a", "to": "b"}],
}
BODY = json.dumps(SMALL, indent=2)


def _block(attributes: list[list[str]], source: str = BODY) -> dict[str, object]:
    return {"t": "CodeBlock", "c": [["", ["drawspec"], attributes], source]}


def _ast(*blocks: object) -> dict[str, object]:
    return {"pandoc-api-version": [1, 23], "meta": {}, "blocks": list(blocks)}


def test_pandoc_html_is_inline_render_and_nested_blocks_are_reached() -> None:
    other = {"t": "CodeBlock", "c": [["", ["python"], []], "print(1)"]}
    listed = {"t": "BulletList", "c": [[_block([["items", "true"]])]]}
    out = filter_document(_ast(_block([]), other, listed), "html5", Path("unused"))
    first, kept, nested = out["blocks"]
    assert first == {"t": "RawBlock", "c": ["html", f'<div class="drawspec">{render(SMALL)}</div>']}
    assert kept == other
    assert nested["c"][0][0]["c"][1] == (f'<div class="drawspec">{render(SMALL, items=True)}</div>')


def test_pandoc_other_targets_get_a_standalone_image(tmp_path: Path) -> None:
    out = filter_document(_ast(_block([["theme", "blueprint"]])), "docx", tmp_path)
    image = out["blocks"][0]["c"][0]
    assert image["t"] == "Image"
    path = Path(image["c"][2][0])
    assert path.parent == tmp_path
    assert path.read_text("utf-8") == render(SMALL, "blueprint", "standalone")


def test_pandoc_refusal_names_the_block(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(FenceError, match=r"drawspec block 1 \(#x\): .*/version"):
        filter_document(
            _ast({"t": "CodeBlock", "c": [["x", ["drawspec"], []], '{"kind": "flow"}']}),
            "html",
            Path("unused"),
        )
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps(_ast(_block([], "{")))))
    assert pandoc_main(["html5"]) == 1
    assert "not JSON" in capsys.readouterr().err


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_pandoc_runs_the_filter(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text(f"Intro.\n\n```drawspec\n{BODY}\n```\n", encoding="utf-8")
    script = tmp_path / "filter"
    script.write_text(f'#!/bin/sh\nexec {sys.executable} -m drawspec.pandoc "$@"\n')
    script.chmod(0o755)
    done = subprocess.run(
        ["pandoc", str(page), "--filter", str(script), "-t", "html5"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert render(SMALL) in done.stdout


def _sphinx(
    tmp_path: Path, builder: str, page: str, conf: str = ""
) -> subprocess.CompletedProcess[str]:
    source = tmp_path / "src"
    source.mkdir(exist_ok=True)
    (source / "conf.py").write_text(f'extensions = ["drawspec.sphinx"]\n{conf}', encoding="utf-8")
    (source / "index.rst").write_text(page, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "sphinx", "-q", "-b", builder, str(source), str(tmp_path / builder)],
        capture_output=True,
        text=True,
    )


def _directive(options: str = "", body: str = BODY) -> str:
    return f"Title\n=====\n\n.. drawspec::\n{options}\n{textwrap.indent(body, '   ')}\n"


def test_sphinx_html_is_inline_render(tmp_path: Path) -> None:
    pytest.importorskip("sphinx")
    done = _sphinx(tmp_path, "html", _directive("   :theme: blueprint\n   :items:\n"))
    assert done.returncode == 0, done.stderr
    html = (tmp_path / "html" / "index.html").read_text("utf-8")
    assert f'<div class="drawspec">{render(SMALL, "blueprint", items=True)}</div>' in html


def test_sphinx_site_defaults(tmp_path: Path) -> None:
    pytest.importorskip("sphinx")
    done = _sphinx(
        tmp_path, "html", _directive(), 'drawspec_theme = "blueprint"\ndrawspec_items = True\n'
    )
    assert done.returncode == 0, done.stderr
    html = (tmp_path / "html" / "index.html").read_text("utf-8")
    assert render(SMALL, "blueprint", items=True) in html


def test_sphinx_latex_gets_the_standalone_file(tmp_path: Path) -> None:
    pytest.importorskip("sphinx")
    done = _sphinx(tmp_path, "latex", _directive())
    assert done.returncode == 0 and "WARNING" not in done.stderr, done.stderr
    files = list((tmp_path / "latex").glob("*.svg"))
    assert [path.read_text("utf-8") for path in files] == [render(SMALL, None, "standalone")]


def test_sphinx_refusal_names_file_and_line(tmp_path: Path) -> None:
    pytest.importorskip("sphinx")
    done = _sphinx(tmp_path, "html", _directive(body='{"kind": "flow"}'))
    assert "index.rst:4" in done.stderr and "/version" in done.stderr, done.stderr
