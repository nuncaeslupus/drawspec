"""`drawspec.browser.handle`: the one call the browser worker makes."""

from __future__ import annotations

import json
from importlib import resources
from typing import Any

from drawspec.browser import handle
from drawspec.examples import EXAMPLES

FLOW: dict[str, Any] = {
    "version": 1,
    "kind": "flow",
    "nodes": [{"id": "a", "text": "Start"}, {"id": "b", "text": "End"}],
    "edges": [{"from": "a", "to": "b"}],
}


def call(**request: Any) -> dict[str, Any]:
    response: dict[str, Any] = json.loads(handle(json.dumps(request)))
    return response


def test_handle_valid_flow_returns_svg() -> None:
    response = call(document=json.dumps(FLOW))
    assert response["svg"].startswith("<svg")
    assert response["warnings"] == []
    assert "error" not in response


def test_handle_document_as_object_returns_svg() -> None:
    assert call(document=FLOW)["svg"].startswith("<svg")


def test_handle_refusal_returns_error_with_pointer() -> None:
    broken = {**FLOW, "edges": [{"from": "a", "to": "nowhere"}]}
    error = call(document=json.dumps(broken))["error"]
    assert error["type"] == "DocumentError"
    assert error["pointer"].startswith("/edges/0")
    assert error["violations"][0]["pointer"] == error["pointer"]


def test_handle_text_output_returns_text() -> None:
    response = call(document=EXAMPLES["sequence"], output="text")
    assert response["text"].strip()
    assert "svg" not in response


def test_handle_theme_toml_applies_theme() -> None:
    toml_text = (resources.files("drawspec") / "themes" / "blueprint.toml").read_text()
    themed = call(document=FLOW, theme_toml=toml_text)["svg"]
    assert themed == call(document=FLOW, theme="blueprint")["svg"]
    wide = call(document=FLOW, theme_toml="version = 1\n[canvas]\nwidth = 900.0\n")["svg"]
    assert wide != call(document=FLOW)["svg"]


def test_handle_bad_theme_toml_returns_request_error() -> None:
    assert call(document=FLOW, theme_toml="[canvas")["error"]["type"] == "RequestError"


def test_handle_bad_request_returns_request_error() -> None:
    for request in ("not json", "[]", json.dumps({"document": FLOW, "output": "png"})):
        error = json.loads(handle(request))["error"]
        assert error["type"] == "RequestError"


def test_handle_bad_document_json_names_line() -> None:
    error = call(document='{\n  "version": 1,\n  oops\n}')["error"]
    assert error["type"] == "RequestError"
    assert "line 3" in error["message"]


def test_handle_non_string_theme_toml_returns_request_error() -> None:
    assert call(document=FLOW, theme_toml=123)["error"]["type"] == "RequestError"


def test_handle_oversized_integer_returns_request_error() -> None:
    huge = "9" * 5000
    for request in (
        '{"document": ' + huge + "}",
        json.dumps({"document": '{"version": ' + huge + "}"}),
    ):
        assert json.loads(handle(request))["error"]["type"] == "RequestError"


def test_handle_standalone_profile_draws_the_sheet() -> None:
    inline = call(document=FLOW, theme="blueprint")["svg"]
    standalone = call(document=FLOW, theme="blueprint", profile="standalone")["svg"]
    assert "#0b2d52" not in inline
    assert "#0b2d52" in standalone  # the blueprint ground


def test_handle_bad_profile_returns_request_error() -> None:
    assert call(document=FLOW, profile="poster")["error"]["type"] == "RequestError"
