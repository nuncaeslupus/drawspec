r"""Simple maths in labels: `$x_1$`, `$\sigma^2$` (see `drawspec.text.maths`)."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
from fontTools.ttLib import TTFont

from drawspec import render
from drawspec.emit import check_embedding_safety
from drawspec.errors import DocumentError, DrawspecError
from drawspec.export import available, font_files, render_png
from drawspec.kinds import TEXT_KINDS
from drawspec.render import render_text
from drawspec.schema import KINDS, parse_document
from drawspec.text.fontlib import MATH_ROLE, bundled_font_path
from drawspec.text.maths import (
    ACCENTS,
    FUNCTIONS,
    SYMBOLS,
    has_maths,
    pieces,
    plain_maths,
    splits_maths,
    words,
)
from drawspec.text.measure import TextMeasurer
from drawspec.text.wrap import wrap
from drawspec.textgrid import plain, spelt
from drawspec.theme import load_theme

REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "reference"

#: Fields that hold words, in any kind.
WORDS = ("text", "label", "caption", "name", "detail", "note", "low", "high")


def _flow(*labels: str, **more: Any) -> dict[str, Any]:
    nodes = [{"id": f"n{index}", "text": label} for index, label in enumerate(labels)]
    return {"version": 1, "kind": "flow", "nodes": nodes, **more}


@pytest.mark.parametrize(
    ("source", "plain"),
    [
        ("$x_1$", "x₁"),
        (r"$\sigma^2$", "σ²"),
        ("$A^T$", "Aᵀ"),
        ("$x_{abc}$", "x_abc"),
        ("$e^{a+b}$", "e^(a+b)"),
        ("$e^{-x^2}$", "e^(−x^2)"),
        (r"$\hat{y}_i=\beta_0+\beta_1x$", "ŷᵢ = β₀ + β₁x"),
        (r"$O(n \log n)$", "O(n log n)"),
        (r"$x \in \mathbb{R}^n$", "x ∈ ℝⁿ"),
        (r"$x_{\text{in}}$", "xᵢₙ"),
        ("$-1$", "−1"),
        ("$x^{a^b c}$", "x^(a^bc)"),
        ("$x^{a^{bc}}$", "x^(a^(bc))"),
        ("($n$), from $a$ to $b$.", "(n), from a to b."),
    ],
)
def test_maths_is_read_and_spelt_in_unicode(source: str, plain: str) -> None:
    assert has_maths(source)
    assert plain_maths(source) == plain


@pytest.mark.parametrize(
    "text",
    [
        "$5 to $10",
        "$5, or US$ 6",
        "US$5",
        "from $5 a month to $10 a month",
        "$HOME/$PATH",
        "${a}${b}",
        "a$b$c",
        "$ x $",
        "$$",
        "$x_$",
        "$x_{1$",
        "$" + "x" * 300 + "$",
    ],
)
def test_a_dollar_that_is_not_maths_is_a_dollar(text: str) -> None:
    assert not has_maths(text)
    assert plain_maths(text) == text
    assert words(text) == text.split()
    assert escape_free(render(_flow(f"cost {text[:15]}"))).count("$") == text[:15].count("$")


def escape_free(svg: str) -> str:
    return "".join(re.findall(r">([^<]*)<", re.sub(r"<title.*?</title>", "", svg)))


def test_variables_slant_words_do_not_and_bold_is_in_the_characters() -> None:
    assert pieces("$x$")[0].text == "𝑥"
    assert pieces("$h$")[0].text == "ℎ"
    assert pieces(r"$\theta$")[0].text == "𝜃"
    assert pieces(r"$\Sigma$")[0].text == "Σ"
    assert pieces(r"$\log$")[0].text == "log"
    assert pieces("$x_1$", bold=True)[0].text == "𝒙"
    assert pieces("$x_1$", bold=True)[1].text == "𝟏"
    assert pieces("$az$")[0].text == "𝑎𝑧"
    assert pieces(r"$\alpha\omega\epsilon\varphi\phi$")[0].text == "𝛼𝜔𝜖𝜑𝜙"


def test_spaces_an_author_types_do_not_change_the_maths() -> None:
    assert pieces("$a+b=c$") == pieces("$a + b = c$")


def test_the_maths_face_has_every_character_the_notation_can_write() -> None:
    known = TTFont(bundled_font_path(MATH_ROLE)).getBestCmap()
    letters = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    sources = [f"${letter}$" for letter in letters + "0123456789+-=<>()[]|/!'*,.:"]
    sources += [rf"$\{name}$" for name in (*SYMBOLS, *FUNCTIONS)]
    sources += [rf"$\{name}{{x}}$" for name in (*ACCENTS, "mathbf", "text")]
    sources += [rf"$\mathbb{{{letter}}}$" for letter in letters]
    missing = {
        f"{source}: U+{ord(character):04X}"
        for source in sources
        for bold in (False, True)
        for piece in pieces(source, bold=bold)
        if piece.maths
        for character in piece.text
        if ord(character) not in known
    }
    assert not missing


def test_an_unsupported_command_is_refused_by_name() -> None:
    with pytest.raises(DocumentError, match=r"\\frac") as caught:
        render(_flow(r"$\frac{a}{b}$"))
    assert caught.value.violations[0].pointer == "/nodes/0/text"
    render(_flow(r"run `$\frac$` now"))  # code is never maths


def test_code_is_never_maths_whatever_is_beside_it() -> None:
    svg = render(_flow("$x_1$ `$y$`"))
    assert ">$y$<" in svg.replace("> $y$<", ">$y$<") and "𝑦" not in svg
    assert plain("$x_1$ `$x_1$`") == "x₁ $x_1$"
    text = render_text(parse_document(_flow("`$x_1$`")))
    assert "$x_1$" in text


def test_bold_maths_may_hold_an_asterisk() -> None:
    assert "**" not in render(_flow("**$x*y$**"))
    assert "**a*b**" in escape_free(render(_flow("**a*b**")))


def test_an_id_is_a_name_and_not_a_label() -> None:
    node = {"id": r"$\nope$", "text": "a"}
    render({"version": 1, "kind": "flow", "nodes": [node]})


def test_a_formula_is_never_broken_across_lines() -> None:
    theme = load_theme()
    measurer = TextMeasurer(theme.font.stacks(), search_paths=[])
    text = r"the rate $a + b - (c, d)$ of $x_1$, then more"
    assert "$a + b - (c, d)$" in words(text)
    assert splits_maths("$a-b$", 3) and not splits_maths("q-$a$", 2)
    for width in range(75, 240, 9):
        block = wrap(text, width, measurer, theme=theme)
        assert all(line.text.count("$") % 2 == 0 for line in block)
        assert all(line.width <= width for line in block)


def test_maths_is_measured_as_it_is_drawn() -> None:
    measurer = TextMeasurer(search_paths=[])
    face = TTFont(bundled_font_path(MATH_ROLE))
    advance = {c: face["hmtx"][face.getBestCmap()[ord(c)]][0] / 1000 for c in "𝑥1"}
    assert measurer.advance("$x_1$", size=10) == pytest.approx(
        10 * (advance["𝑥"] + 0.7 * advance["1"])
    )
    assert measurer.advance("$x_1$", "mono", 10) == pytest.approx(
        5 * measurer.advance("x", "mono", 10)
    )


def test_a_character_the_face_lacks_is_measured_in_the_one_that_has_it() -> None:
    sketch = load_theme("sketch").font.stacks()
    measurer = TextMeasurer(sketch)
    plain = TextMeasurer(search_paths=[])
    assert measurer.advance("θ", size=10) == pytest.approx(plain.advance("θ", size=10))
    assert plain.advance("ℝ", size=10) == pytest.approx(7.29)


def test_the_line_climbs_back_after_a_script() -> None:
    svg = render(_flow("$x_1$ **and** `code`"))
    moves = [float(value) for value in re.findall(r'\bdy="([^"]+)"', svg)]
    assert len(moves) == 2
    assert sum(moves) == pytest.approx(0)


def _put(document: dict[str, Any], path: tuple[Any, ...], value: str) -> dict[str, Any]:
    changed = copy.deepcopy(document)
    holder: Any = changed
    for step in path[:-1]:
        holder = holder[step]
    holder[path[-1]] = value
    return changed


def _leaves(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    children = (
        value.items()
        if isinstance(value, dict)
        else enumerate(value)
        if isinstance(value, list)
        else ()
    )
    if isinstance(value, str) and path[-1] in WORDS:
        return [path]
    return [leaf for key, child in children for leaf in _leaves(child, (*path, key))]


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_draws_maths_in_its_labels(kind: str) -> None:
    """Whichever road a label takes to the page, its maths is set and not spelt out."""
    drawn = 0
    seen: set[tuple[Any, ...]] = set()
    for file in sorted(REFERENCE.glob("*.json")):
        document = json.loads(file.read_text(encoding="utf-8"))
        if document["kind"] != kind:
            continue
        for path in _leaves(document):
            shape = tuple(step for step in path if isinstance(step, str))
            if shape in seen:
                continue
            seen.add(shape)
            try:
                svg = render(_put(document, path, r"$\sigma_1$"))
            except DocumentError:
                continue  # a name something else refers to, or a field with its own rules
            texts = re.findall(r"<text\b[^>]*>.*?</text>", svg, flags=re.DOTALL)
            assert not [t for t in texts if "$" in t and "Mono" not in t], shape
            drawn += any("𝜎" in text or "𝝈" in text for text in texts)
    assert drawn, f"no field of {kind} took maths"


@pytest.mark.parametrize("kind", TEXT_KINDS)
def test_every_text_drawing_spells_maths_in_unicode(kind: str) -> None:
    seen: set[tuple[Any, ...]] = set()
    for file in sorted(REFERENCE.glob("*.json")):
        document = json.loads(file.read_text(encoding="utf-8"))
        if document["kind"] != kind:
            continue
        for path in _leaves(document):
            shape = tuple(step for step in path if isinstance(step, str))
            if shape in seen:
                continue
            seen.add(shape)
            if (kind, shape) == ("railroad", ("rules", "name")):
                continue  # code, as a grammar's names are
            try:
                text = render_text(parse_document(_put(document, path, r"$\sigma_1$")))
            except DrawspecError:
                continue  # no text form, no room, or a field with its own rules
            assert "sigma" not in text, shape


def test_a_kind_that_rewrites_its_words_leaves_the_maths_alone() -> None:
    from drawspec.kinds.balloons import _upper
    from drawspec.kinds.treemap import bold

    assert bold(r"rate $\alpha + b$, `x`") == r"**rate** **$\alpha + b$****,** `x`"
    assert _upper(r"rate $\alpha + b$ now") == r"RATE $\alpha + b$ NOW"


def test_standalone_embeds_the_maths_face_and_inline_names_it() -> None:
    document = _flow(r"Loss $\bar{x}_1$")
    inline, alone = render(document), render(document, profile="standalone")
    assert "@font-face" not in inline and "STIX Two Math" in inline
    assert "font-family:'STIX Two Math'" in alone
    assert not check_embedding_safety(alone, load_theme(), profile="standalone")
    assert "@font-face" not in render(_flow("Loss"), profile="standalone")


def test_titles_and_text_drawings_say_maths_in_unicode() -> None:
    document = _flow("$x_1$", title=r"The $\sigma^2$ rule")
    assert ">The σ² rule</title>" in render(document)
    text = render_text(parse_document(document))
    assert "x₁" in text and "$" not in text


def test_an_ascii_drawing_names_its_symbols() -> None:
    assert spelt(plain(r"$10^6 \leq \sigma^2$"), "ascii") == "10^6 <= sigma^2"
    assert spelt("x₁ ∈ ℝ, 5 m²", "ascii") == "x1 in R, 5 m^2"


def test_a_neurons_label_counts_what_is_drawn() -> None:
    layers = [
        {"id": "a", "size": 1, "text": "In", "labels": ["$x_1$"]},
        {"id": "b", "size": 1, "text": "Out", "labels": [r"$\hat{y}$"]},
    ]
    document = {"version": 1, "kind": "neuralnet", "style": "neurons", "layers": layers}
    assert "𝑥" in render(document)


@pytest.mark.skipif(not available(), reason="the png extra is not installed")
def test_a_png_keeps_the_text_around_maths_in_its_own_face(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The rasteriser would set the whole line in the maths face, which has it all."""
    from drawspec import export

    handed: list[str] = []
    monkeypatch.setattr(
        export, "_renderer", lambda: lambda svg_string, **_: handed.append(svg_string)
    )
    render_png(_flow("Loss $x_1$ now", "plain words"))
    render_png(_flow("in θ", sketch={"seed": 1}))
    texts = re.findall(r"<text\b.*?</text>", handed[0])
    maths, plain = texts
    assert maths.count(" x=") == 5  # the line, then: Loss, x, 1, now
    assert "text-anchor" not in maths
    assert plain.count(" x=") == 1  # untouched
    assert re.search(r"font-family=\"'DejaVu Sans'\"[^>]*>θ<", handed[1])
    assert bundled_font_path(MATH_ROLE) in font_files(load_theme())


def test_a_theme_names_its_own_maths_face(tmp_path: Path) -> None:
    theme = tmp_path / "t.toml"
    stack = '["No Such Math", "STIX Two Math"]'
    theme.write_text(f'version = 1\nname = "t"\n[font]\nmath = {stack}\n', encoding="utf-8")
    with pytest.warns(match="No Such Math"):
        svg = render(_flow("$x$"), theme=load_theme(theme), profile="standalone")
    assert "@font-face" in svg
    assert "'No Such Math', 'STIX Two Math'" in svg
