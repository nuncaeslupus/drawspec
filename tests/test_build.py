"""`drawspec build` draws each *.drawspec.json beside itself and checks for drift."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from drawspec.build import build
from drawspec.cli import main
from drawspec.export import DARK_INK
from drawspec.render import render

DOC = {
    "version": 1,
    "kind": "flow",
    "nodes": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
    "edges": [{"from": "a", "to": "b"}],
}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "flow.drawspec.json").write_text(json.dumps(DOC), "utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "skip.drawspec.json").write_text("{}", "utf-8")
    (tmp_path / "other.json").write_text("{}", "utf-8")
    return tmp_path


def test_build_then_check_is_clean(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["build", str(tree)]) == 0
    svg = tree / "docs" / "flow.svg"
    assert svg.read_text("utf-8") == render(DOC, None, "standalone")
    assert not (tree / ".git" / "skip.svg").exists()
    assert main(["build", "--check", str(tree)]) == 0
    capsys.readouterr()
    # A second build writes nothing.
    assert build([tree]) == [build([tree], check=True)[0]]
    assert build([tree])[0].written == ()


def test_check_fails_on_stale_and_missing(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["build", "--check", str(tree)]) == 1
    assert "stale" in capsys.readouterr().err
    assert not (tree / "docs" / "flow.svg").exists()
    main(["build", str(tree)])
    changed = {**DOC, "title": "Changed"}
    (tree / "docs" / "flow.drawspec.json").write_text(json.dumps(changed), "utf-8")
    assert main(["build", "--check", str(tree)]) == 1
    assert "flow.svg" in capsys.readouterr().err


def test_dark_swaps_only_the_ink(tree: Path) -> None:
    assert main(["build", "--dark", str(tree)]) == 0
    light = (tree / "docs" / "flow.svg").read_text("utf-8")
    dark = (tree / "docs" / "flow.dark.svg").read_text("utf-8")
    assert DARK_INK in dark and DARK_INK not in light
    assert len(dark.splitlines()) == len(light.splitlines())


def test_refusal_names_the_document(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tree / "bad.drawspec.json").write_text('{"version": 1, "kind": "nope"}', "utf-8")
    assert main(["build", str(tree)]) == 1
    assert "bad.drawspec.json" in capsys.readouterr().err
    assert (tree / "docs" / "flow.svg").exists()  # the others still build


def test_nothing_found(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["build", str(tmp_path)]) == 0
    assert "no *.drawspec.json" in capsys.readouterr().err


def test_versioned_names_and_odd_files(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for version in ("v1", "v2"):
        (tree / f"flow.{version}.drawspec.json").write_text(json.dumps(DOC), "utf-8")
    (tree / ".drawspec.json").write_text(json.dumps(DOC), "utf-8")
    (tree / "docs" / "flow.svg").write_bytes(b"\xff\xfe not utf-8")
    assert main(["build", "--dark", str(tree)]) == 1  # the nameless one only
    assert ".drawspec.json" in capsys.readouterr().err
    for name in ("flow.v1.svg", "flow.v2.svg", "flow.v1.dark.svg", "flow.v2.dark.svg"):
        assert (tree / name).is_file()
    assert (tree / "docs" / "flow.svg").read_text("utf-8").startswith("<svg")


def test_build_sketch_twice_no_diff(tmp_path: Path) -> None:
    """Gate `build_check_diff_files == 0`: a sketched document rebuilds identically."""
    sketched = {
        "version": 1,
        "kind": "flow",
        "sketch": True,
        "nodes": [{"id": "a", "text": "Start"}, {"id": "b", "text": "End"}],
        "edges": [{"from": "a", "to": "b"}],
    }
    (tmp_path / "sketch.drawspec.json").write_text(json.dumps(sketched), encoding="utf-8")
    assert main(["build", str(tmp_path)]) == 0
    first = (tmp_path / "sketch.svg").read_text(encoding="utf-8")
    assert 'data-ds-seed="0"' in first
    assert main(["build", "--check", str(tmp_path)]) == 0
    seeded = {**sketched, "sketch": {"seed": 9}}
    (tmp_path / "sketch.drawspec.json").write_text(json.dumps(seeded), encoding="utf-8")
    main(["build", str(tmp_path)])
    assert 'data-ds-seed="9"' in (tmp_path / "sketch.svg").read_text(encoding="utf-8")


def test_fences_pin_the_sketch_seed() -> None:
    from drawspec.fence import draw_fence

    source = json.dumps(
        {"version": 1, "kind": "flow", "sketch": True, "nodes": [{"id": "a", "text": "A"}]}
    )
    assert draw_fence(source) == draw_fence(source)
    assert 'data-ds-seed="0"' in draw_fence(source)
