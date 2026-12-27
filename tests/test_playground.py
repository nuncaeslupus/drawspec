"""The browser loader (`docs/playground/drawspec.js`) in real headless Chromium.

The tests serve a temporary directory over local HTTP holding the page under
test, the loader and worker, the wheel built from this checkout, Pyodide from
its npm package and a fonttools wheel, so nothing is fetched from a CDN. The
browser is driven by `tests/playground_driver.cjs` through Node's Playwright, so
the Python side takes no dependency on it.

Everything is skipped when Node, Playwright, Chromium or the assets are
unavailable, unless `DRAWSPEC_REQUIRE_BROWSER=1`, which CI and the task gate set:
then the same conditions fail.

The npm and PyPI downloads are cached in `.playground-cache/` (gitignored).
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NoReturn

import pytest

from drawspec.render import render

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".playground-cache"
PLAYGROUND = ROOT / "docs" / "playground"
PYODIDE_VERSION = "0.28.3"
FONTTOOLS = "fonttools==4.56.0"
DRIVER = Path(__file__).with_name("playground_driver.cjs")
PAGE_DRIVER = Path(__file__).with_name("playground_page_driver.cjs")
INTERACT_DRIVER = Path(__file__).with_name("interact_driver.cjs")
FIRST_RENDER_BUDGET_MS = 8000

PAGE = """<!doctype html>
<meta charset="utf-8">
<title>loader test</title>
<script type="module">
  import { load } from "./drawspec.js";
  window.dsConfig = {
    indexURL: "./pyodide/",
    wheelURL: "./drawspec.whl",
    fonttoolsURL: "./fonttools.whl",
  };
  try {
    window.ds = await load(window.dsConfig);
    window.dsReady = {};
  } catch (error) {
    window.dsReady = { error: String(error.message) };
  }
</script>
"""


def _unavailable(reason: str) -> NoReturn:
    if os.environ.get("DRAWSPEC_REQUIRE_BROWSER") == "1":
        pytest.fail(f"DRAWSPEC_REQUIRE_BROWSER=1 but {reason}")
    pytest.skip(reason)


def _run(*command: str, cwd: Path, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False
    )


def _pyodide_dir() -> Path:
    """The `pyodide` npm package at the pinned version, installed once into the cache."""
    package = CACHE / "node_modules" / "pyodide"
    if not (package / "pyodide.mjs").exists():
        if shutil.which("npm") is None:
            _unavailable("npm is not installed, so Pyodide cannot be fetched")
        CACHE.mkdir(exist_ok=True)
        done = _run("npm", "install", "--no-save", f"pyodide@{PYODIDE_VERSION}", cwd=CACHE)
        if done.returncode != 0:
            _unavailable(f"npm could not install pyodide@{PYODIDE_VERSION}: {done.stderr[-300:]}")
    return package


def _fonttools_wheel() -> Path:
    cached = sorted((CACHE / "wheels").glob("fonttools-*.whl"))
    if not cached:
        CACHE.mkdir(exist_ok=True)
        done = _run(
            "uv", "run", "--no-sync", "pip", "download", "--no-deps", "--only-binary=:all:",
            "--platform", "any", "--python-version", "3.13", FONTTOOLS,
            "-d", str(CACHE / "wheels"),
            cwd=ROOT,
        )  # fmt: skip
        if done.returncode != 0:
            done = _run(
                "python3", "-m", "pip", "download", "--no-deps", "--only-binary=:all:",
                "--platform", "any", "--python-version", "3.13", FONTTOOLS,
                "-d", str(CACHE / "wheels"),
                cwd=ROOT,
            )  # fmt: skip
        cached = sorted((CACHE / "wheels").glob("fonttools-*.whl"))
        if not cached:
            _unavailable(f"could not download {FONTTOOLS}: {done.stderr[-300:]}")
    return cached[0]


def _drawspec_wheel(into: Path) -> Path:
    done = _run("uv", "build", "--wheel", "--out-dir", str(into), cwd=ROOT)
    wheels = sorted(into.glob("drawspec-*.whl"))
    if done.returncode != 0 or not wheels:
        _unavailable(f"could not build the drawspec wheel: {done.stderr[-300:]}")
    return wheels[0]


class _Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map: dict[str, str] = {  # noqa: RUF012
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "text/javascript",
        ".js": "text/javascript",
        ".wasm": "application/wasm",
        ".whl": "application/zip",
    }

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    if shutil.which("node") is None:
        _unavailable("node is not installed")
    pyodide = _pyodide_dir()
    fonttools = _fonttools_wheel()
    root = tmp_path_factory.mktemp("site")
    built = tmp_path_factory.mktemp("wheel")
    shutil.copy(_drawspec_wheel(built), root / "drawspec.whl")
    shutil.copy(fonttools, root / "fonttools.whl")
    for source in PLAYGROUND.iterdir():
        if source.suffix in {".js", ".css", ".html", ".json"}:
            shutil.copy(source, root / source.name)
    shutil.copy(ROOT / "schema" / "drawspec-v1.schema.json", root / "schema.json")
    (root / "loader.html").write_text(PAGE)
    shutil.copytree(pyodide, root / "pyodide", ignore=shutil.ignore_patterns("node_modules"))

    handler = functools.partial(_Handler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()


def _serve(root: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(_Handler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


@pytest.fixture(scope="module")
def interact_results(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """`interact.js` over a chain a → b → c drawn natively, with and without items,
    and a chain a → b → c → d → e, items on, to step through.

    No Pyodide: enhancing is plain JavaScript over the SVG the CLI writes.
    """
    if shutil.which("node") is None:
        _unavailable("node is not installed")
    chain = {
        "version": 1,
        "kind": "flow",
        "nodes": [{"id": n, "text": n.upper()} for n in "abc"],
        "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}],
    }
    root = tmp_path_factory.mktemp("interact")
    shutil.copy(PLAYGROUND / "interact.js", root / "interact.js")
    tagged = render(chain, items=True).replace("<svg ", '<svg id="tagged" ', 1)
    plain = render(chain).replace("<svg ", '<svg id="plain" ', 1)
    long_chain = {
        **chain,
        "nodes": [{"id": n, "text": n.upper()} for n in "abcde"],
        "edges": [{"from": a, "to": b} for a, b in zip("abcd", "bcde", strict=True)],
    }
    steps = render(long_chain, items=True).replace("<svg ", '<svg id="steps" ', 1)
    family_document = {
        "version": 1,
        "kind": "familytree",
        "people": [
            {"id": "mum", "text": "Mum", "sex": "female"},
            {"id": "dad", "text": "Dad", "sex": "male"},
            {"id": "kid", "text": "Kid", "sex": "female"},
        ],
        "couples": [{"between": ["mum", "dad"], "children": ["kid"]}],
    }
    family = render(family_document, items=True).replace("<svg ", '<svg id="family" ', 1)
    timeline_document = {
        "version": 1,
        "kind": "timeline",
        "items": [{"id": n, "text": n.upper()} for n in "abc"],
        "spans": [{"text": "first two", "from": "a", "to": "b"}],
    }
    timeline = render(timeline_document, items=True).replace("<svg ", '<svg id="timeline" ', 1)
    timeline += render(timeline_document, items=True).replace("<svg ", '<svg id="tsteps" ', 1)
    (root / "enhance.html").write_text(
        f"<!doctype html><body>{tagged}{plain}{steps}{family}{timeline}</body>"
    )
    server, url = _serve(root)
    try:
        yield _drive(INTERACT_DRIVER, url)
    finally:
        server.shutdown()


def _drive(driver: Path, site: str) -> dict[str, Any]:
    npm_root = _run("npm", "root", "-g", cwd=ROOT).stdout.strip()
    env = {
        **os.environ,
        "NODE_PATH": os.pathsep.join(filter(None, [npm_root, os.environ.get("NODE_PATH", "")])),
    }
    done = subprocess.run(
        ["node", str(driver), site],
        capture_output=True, text=True, timeout=600, check=False, env=env,
    )  # fmt: skip
    if done.returncode == 3:
        _unavailable(done.stderr.strip())
    assert done.returncode == 0, done.stderr
    parsed: dict[str, Any] = json.loads(done.stdout)
    assert "loadError" not in parsed, parsed.get("loadError")
    return parsed


@pytest.fixture(scope="module")
def results(site: str) -> dict[str, Any]:
    return _drive(DRIVER, site)


@pytest.fixture(scope="module")
def page_results(site: str) -> dict[str, Any]:
    """The playground page driven in one browser session; see playground_page_driver.cjs."""
    return _drive(PAGE_DRIVER, site)


def test_loader_render_returns_svg(results: dict[str, Any]) -> None:
    assert results["render"]["svg"].startswith("<svg")
    assert results["render"]["warnings"] == []
    # A document as JSON text renders the same as the object.
    assert results["renderString"] == results["render"]


def test_loader_render_text_returns_text(results: dict[str, Any]) -> None:
    assert results["text"]["text"].strip()
    assert "svg" not in results["text"]


def test_loader_refusal_resolves_error(results: dict[str, Any]) -> None:
    error = results["refusal"]["error"]
    assert error["type"] == "DocumentError"
    assert error["pointer"].startswith("/edges/0")
    assert results["refusal"]["warnings"] == []
    assert results["malformed"]["error"]["type"] == "RequestError"


def test_loader_superseded_request_resolves_superseded(results: dict[str, Any]) -> None:
    burst = results["superseded"]
    assert burst["first"]["svg"].startswith("<svg")
    assert burst["replaced"] == {"superseded": True}
    assert burst["last"]["svg"].startswith("<svg")
    # The instance serves requests normally after a burst.
    assert results["afterBurst"]["svg"].startswith("<svg")


def test_loader_rejects_on_runtime_failure(results: dict[str, Any]) -> None:
    assert "missing.whl" in results["missingWheel"]


def test_page_first_render_within_budget(page_results: dict[str, Any]) -> None:
    first = page_results["firstRender"]
    assert first["svg"].startswith("<svg"), first
    # Measured in the page from navigation start: runtime boot plus the first drawing.
    print(f"playground_cold_first_render_ms={first['ms']}")  # shown by -rP
    assert first["ms"] <= FIRST_RENDER_BUDGET_MS, f"playground_cold_first_render_ms={first['ms']}"
    assert page_results["loading"]["seen"], "no progress line with elapsed seconds while loading"


def test_page_refusal_marks_line(page_results: dict[str, Any]) -> None:
    refusal = page_results["refusal"]
    assert refusal["expectedLine"] > 1
    assert refusal["markedLines"] == [refusal["expectedLine"]]
    assert refusal["message"], "the refusal shows no message"
    assert f"line {refusal['expectedLine']}" in refusal["message"]
    assert refusal["dimmed"], "the last good drawing should stay, dimmed"
    assert refusal["svgKept"]
    # Malformed JSON names its own line.
    assert refusal["malformedMarked"] == [refusal["malformedLine"]]


def test_page_refusal_is_underlined(page_results: dict[str, Any]) -> None:
    assert page_results["editor"]["underlined"] >= 1


def test_page_completes_values_and_fields_from_the_schema(page_results: dict[str, Any]) -> None:
    editor = page_results["editor"]
    assert '"thought"' in editor["values"], editor["values"]
    assert "tail" in editor["keys"] and "text" not in editor["keys"], editor["keys"]
    assert '"tail": ""' in editor["accepted"], editor["accepted"]


def test_page_cheat_sheet_lists_the_kind(page_results: dict[str, Any]) -> None:
    sheet = page_results["editor"]["sheet"]
    assert sheet["kind"] == "balloons"
    assert "Each item in balloons[]" in sheet["sections"], sheet["sections"]
    assert sheet["copies"] > 0


@pytest.fixture(scope="module")
def schema_help() -> dict[str, Any]:
    """`schema-help.js` (completions, hover, cheat sheet) in Node; no browser."""
    if shutil.which("node") is None:
        _unavailable("node is not installed")
    done = subprocess.run(
        [
            "node",
            str(Path(__file__).with_name("schema_help_driver.mjs")),
            str(ROOT / "schema" / "drawspec-v1.schema.json"),
            str(PLAYGROUND / "examples.json"),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    result: dict[str, Any] = json.loads(done.stdout)
    return result


def test_schema_help_completes_by_position(schema_help: dict[str, Any]) -> None:
    assert '"balloons"' in schema_help["kindless"] and '"flow"' in schema_help["kindless"]
    assert {"nodes", "edges", "groups"} <= set(schema_help["flowKeys"])
    assert "kind" not in schema_help["flowKeys"] and "version" not in schema_help["flowKeys"]
    assert "to" in schema_help["edgeKeys"] and "from" not in schema_help["edgeKeys"]
    assert "subtitle" in schema_help["nested"]
    assert schema_help["booleans"] == ["true", "false"]
    assert schema_help["noKind"] is None  # nothing to say before the kind is known


def test_schema_help_edge_cases(schema_help: dict[str, Any]) -> None:
    assert '"shout"' in schema_help["escapedKey"]  # a key written with \\u escapes
    assert schema_help["oddSpace"] is True  # a non-JSON space does not stall the scan
    assert schema_help["midValue"] == {"end": 13, "colon": False}
    assert schema_help["midValueFull"] == {"end": 17, "colon": False}  # "spe|ech" replaced whole
    assert schema_help["keyWithColon"] == {"end": 8, "colon": True}
    assert schema_help["keyColonNextLine"] is True
    sections = schema_help["chartSections"]
    assert any(s.startswith("axes.horizontal") for s in sections), sections
    assert any(s.startswith("axes.vertical") for s in sections), sections


def test_schema_help_describes_the_field_under_the_pointer(schema_help: dict[str, Any]) -> None:
    hover = schema_help["hoverKey"]
    assert hover["name"] == "label" and hover["type"] == "string" and hover["description"]
    assert schema_help["hoverValue"] == "label"
    assert schema_help["hoverPunctuation"] is None


def test_samples_keep_the_fewest_items_a_field_accepts() -> None:
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import playground_examples as pe
    finally:
        sys.path.pop(0)
    data = json.loads((PLAYGROUND / "examples.json").read_text())
    checked = 0
    for entry in data["kinds"]:
        for path, value in entry["samples"].items():
            if isinstance(value, list):
                assert len(value) >= pe._min_items(entry["kind"], path), (entry["kind"], path)
                checked += 1
    assert checked > 100
    assert pe._min_items("familytree", "couples[].between") == 2
    assert pe._short(["a" * 300, "b" * 300], 2) is None  # a pair too long is left out, not cut


def test_cheat_sheet_covers_every_kind(schema_help: dict[str, Any]) -> None:
    sheets = schema_help["sheets"]
    assert len(sheets) == len(json.loads((PLAYGROUND / "examples.json").read_text())["kinds"])
    for kind, sheet in sheets.items():
        assert sheet["sections"][0] == kind, kind
        assert sheet["sections"][-1] == "Fields every kind has", kind
        assert sheet["examples"] > 0, kind
    assert "balloons[]" in sheets["balloons"]["sections"]


def test_page_share_url_round_trips(page_results: dict[str, Any]) -> None:
    shared = page_results["share"]
    assert shared["fragment"].startswith("#v1:")
    assert shared["restored"] == shared["original"]
    assert shared["original"]["theme"] == "blueprint"
    assert shared["original"]["view"] == "text"
    assert shared["restoredDrawing"], "the shared link restored the source but drew nothing"


def test_examples_json_is_current() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "playground_examples.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_fences_fallback_draws_and_refuses(results: dict[str, Any]) -> None:
    fences = results["fences"]
    assert fences["counts"] == {"drawn": 2, "refused": 1}
    assert fences["drawings"] == 2
    assert fences["tagged"]
    assert fences["sameAsRender"]
    assert fences["refusedNote"].startswith("drawspec: ") and "/edges/0" in fences["refusedNote"]
    assert fences["python"] == "print(1)"


def test_loader_rejects_after_terminate(results: dict[str, Any]) -> None:
    assert "terminated" in results["afterTerminate"]


def test_enhance_highlights_node_and_edges(interact_results: dict[str, Any]) -> None:
    before, hover = interact_results["enhanced"], interact_results["hoverB"]
    assert before["tabStops"] == 3  # one per node
    assert all(row["lit"] == row["faded"] == 0 for key, row in before.items() if key != "tabStops")
    # b and both its edges light up, wholly; a and c fade, wholly.
    for key in ("node:b", "edge:0", "edge:1"):
        assert hover[key]["lit"] > 0 and hover[key]["faded"] == hover[key]["plain"] == 0, key
    for key in ("node:a", "node:c"):
        assert hover[key]["faded"] > 0 and hover[key]["lit"] == 0, key
    leave = interact_results["afterLeave"]
    assert all(row["lit"] == row["faded"] == 0 for k, row in leave.items() if k != "tabStops")
    focus = interact_results["focusA"]
    assert focus["node:a"]["lit"] > 0 and focus["edge:0"]["lit"] > 0
    assert focus["node:c"]["faded"] > 0 and focus["edge:1"]["faded"] > 0
    # The pointer wins while both hold an item; leaving gives focus its item back.
    assert interact_results["hoverCWhileFocused"]["node:c"]["lit"] > 0
    assert interact_results["hoverCWhileFocused"]["node:a"]["lit"] == 0
    back = interact_results["focusAfterLeave"]
    assert back["node:a"]["lit"] > 0 and back["node:a"]["faded"] == 0
    assert back["node:c"]["faded"] > 0
    # Every opacity is its own start or 0.18 of it, the half-transparent node:c text included.
    states = ("enhanced", "hoverB", "afterLeave", "focusA", "hoverCWhileFocused", "focusAfterLeave")
    for state in (*states, "disposed", "plain"):
        assert all(
            row["wrong"] == 0 for k, row in interact_results[state].items() if k != "tabStops"
        ), state
    assert hover["node:c"]["faded"] > 0
    disposed = interact_results["disposed"]
    assert disposed["tabStops"] == 0
    assert all(row["lit"] == row["faded"] == 0 for k, row in disposed.items() if k != "tabStops")


def test_enhance_noop_without_attributes(interact_results: dict[str, Any]) -> None:
    plain = interact_results["plain"]
    assert plain["tabStops"] == 0
    assert set(plain) == {"(none)", "tabStops"}
    assert plain["(none)"]["lit"] == plain["(none)"]["faded"] == 0


def _rows(state: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in state.items() if k not in ("tabStops", "step", "returned")}


def _unstepped(state: dict[str, Any]) -> bool:
    return all(row["lit"] == row["faded"] == row["wrong"] == 0 for row in _rows(state).values())


def _check_step(state: dict[str, Any], k: int) -> None:
    """Step k: edges below k and the nodes they touch shown, everything later faded."""
    assert state["step"] == k
    rows = _rows(state)
    assert all(row["lit"] == row["wrong"] == 0 for row in rows.values()), k
    shown = {f"edge:{n}" for n in range(k)} | {f"node:{c}" for c in "abcde"[: k + 1] if k}
    for key in [f"edge:{n}" for n in range(4)] + [f"node:{c}" for c in "abcde"]:
        row = rows[key]
        if key in shown:
            assert row["faded"] == 0 and row["plain"] > 0, (k, key)
        else:
            assert row["plain"] == 0 and row["faded"] > 0, (k, key)


def test_enhance_step_reveals_edges_in_order(interact_results: dict[str, Any]) -> None:
    assert interact_results["stepSteps"] == 4
    start = interact_results["stepStart"]
    assert start["step"] == 0 and _unstepped(start)
    forward = interact_results["stepForward"]
    for k, state in enumerate(forward[:4], start=1):
        assert state["returned"] == k
        _check_step(state, k)
    # next() at the last step stays there.
    assert forward[4]["returned"] == 4
    _check_step(forward[4], 4)


def test_enhance_step_previous_and_reset(interact_results: dict[str, Any]) -> None:
    back = interact_results["stepBack"]
    assert [state["returned"] for state in back] == [3, 2]
    _check_step(back[0], 3)
    _check_step(back[1], 2)
    reset = interact_results["stepReset"]
    assert reset["returned"] == 0 and _unstepped(reset)
    at_zero = interact_results["stepPreviousAtZero"]
    assert at_zero["returned"] == 0 and _unstepped(at_zero)


def test_enhance_step_suspends_hover_until_step_zero(interact_results: dict[str, Any]) -> None:
    # At step 4 everything shows; hovering node a highlights nothing.
    _check_step(interact_results["stepHoverSuspended"], 4)
    # Back at step 0, hover highlights as it does without stepping.
    hover = _rows(interact_results["stepHoverAtZero"])
    assert hover["node:e"]["lit"] > 0 and hover["edge:3"]["lit"] > 0
    assert hover["node:a"]["faded"] > 0 and hover["node:a"]["lit"] == 0


def test_enhance_step_dispose_and_off(interact_results: dict[str, Any]) -> None:
    disposed = interact_results["stepDisposed"]
    assert disposed["step"] == 0 and disposed["tabStops"] == 0 and _unstepped(disposed)
    # Without step: true the handle is the plain dispose function, as before.
    assert interact_results["stepOff"] == {"isFunction": True, "next": "undefined"}
    # A drawing without items steps nowhere.
    assert interact_results["stepPlain"] == {"steps": 0, "next": 0, "step": 0}


def test_page_hover_highlights_flow_node(page_results: dict[str, Any]) -> None:
    hover = page_results["interactive"]["hoverB"]
    assert hover == {"b": True, "edge0": True, "c": False}


def test_page_toggle_off_removes_highlight(page_results: dict[str, Any]) -> None:
    off = page_results["interactive"]["off"]
    assert off == {"pressed": "false", "highlighted": 0, "faded": 0, "hintHidden": True}


def test_page_shortened_label_shows_full_text(page_results: dict[str, Any]) -> None:
    # drawspec wraps a long label rather than cut it; the hint gives it whole, on one line.
    interactive = page_results["interactive"]
    assert interactive["bLines"] > 1
    assert interactive["hint"] == f"b: {interactive['longText']}"


def test_page_neuralnet_hints_name_its_layers_and_neurons(page_results: dict[str, Any]) -> None:
    assert page_results["neuralHints"] == [
        "Input, x2",
        "Input, bias",
        "Output, 1",
        "Output",
        "Input, x2 → Output, 1",
    ]


def _edges(*indexes: int) -> list[str]:
    return sorted(f"edge:{n}" for n in indexes)


def test_page_step_buttons_only_for_ordered_kinds(page_results: dict[str, Any]) -> None:
    step = page_results["step"]
    assert step["flowHidden"], "Step shows for a flow document"
    assert step["shown"], "Step is hidden for a sequence"
    assert step["interactiveOffHidden"], "Step shows with Interactive off"


def test_page_step_reveals_messages_in_order(page_results: dict[str, Any]) -> None:
    step = page_results["step"]
    start = step["start"]
    assert start["status"] == "Step 0 of 4"
    assert start["previousDisabled"] and not start["stepDisabled"]
    assert start["full"] == _edges(0, 1, 2, 3) and start["faded"] == []
    twice = step["twice"]
    assert twice["status"] == "Step 2 of 4"
    assert twice["full"] == _edges(0, 1) and twice["faded"] == _edges(2, 3)
    assert not twice["previousDisabled"] and not twice["stepDisabled"]
    end = step["end"]
    assert end["status"] == "Step 4 of 4" and end["stepDisabled"]
    assert end["full"] == _edges(0, 1, 2, 3)


def test_page_step_previous_goes_back(page_results: dict[str, Any]) -> None:
    back = page_results["step"]["back"]
    assert back["status"] == "Step 1 of 4"
    assert back["full"] == _edges(0) and back["faded"] == _edges(1, 2, 3)


def test_page_step_arrow_keys_with_drawing_focused(page_results: dict[str, Any]) -> None:
    step = page_results["step"]
    assert step["arrowRight"]["status"] == "Step 3 of 4"
    assert step["arrowRight"]["faded"] == _edges(3)
    assert step["arrowLeft"]["status"] == "Step 2 of 4"
    # Arrows in the editor leave the step alone.
    assert step["editorArrow"] == "Step 4 of 4"


def test_page_step_resets_on_edit(page_results: dict[str, Any]) -> None:
    edited = page_results["step"]["edited"]
    assert edited["status"] == "Step 0 of 4" and edited["previousDisabled"]
    assert edited["faded"] == [] and edited["full"] == _edges(0, 1, 2, 3)


def test_page_themes_show_and_follow_system(page_results: dict[str, Any]) -> None:
    theme = page_results["theme"]
    assert theme["unchanged"] == "ready: the wheel theme changes nothing in this drawing"
    assert theme["sheetStatus"] == "ready"  # blueprint's ground drawn: shown standalone
    assert (theme["systemDark"], theme["systemLight"]) == ("dark", "light")
    assert theme["chosenDarkKept"] == "dark"  # a pressed Dark outlasts the system


def test_enhance_steps_through_entries_without_edges(interact_results: dict[str, Any]) -> None:
    entries = interact_results["entrySteps"]
    assert entries["steps"] == 3 and entries["step"] == 2
    assert entries["item:a"]["faded"] == 0 and entries["item:b"]["faded"] == 0
    assert entries["item:c"]["faded"] > 0


def test_enhance_lights_what_an_item_names_with(interact_results: dict[str, Any]) -> None:
    span, entry = interact_results["timelineSpan"], interact_results["timelineEntry"]
    assert span["item:a"]["lit"] > 0 and span["item:b"]["lit"] > 0
    assert span["item:c"]["faded"] > 0 and span["item:c"]["lit"] == 0
    assert entry["span:0"]["lit"] > 0 and entry["item:b"]["lit"] == 0


def test_enhance_lights_every_end_of_a_shared_stroke(interact_results: dict[str, Any]) -> None:
    kid, dad = interact_results["familyKid"], interact_results["familyDad"]
    # The child: its own drop and the couple's lines, which name it in data-ds-also.
    assert kid["edge:0/kid"]["lit"] > 0 and kid["edge:0"]["lit"] > 0
    # A parent: the couple's lines and every child's drop.
    assert dad["edge:0"]["lit"] > 0 and dad["edge:0/kid"]["lit"] > 0
