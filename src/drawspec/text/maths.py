"""Simple maths in a label: `$x_1$`, `$\\sigma^2$`, `$\\bar{x}$`.

One line of symbols, set in the bundled maths face: letters slanted as mathematics
slants them, subscripts and superscripts smaller and shifted. It is a small part of
TeX's notation, and only the part that fits on a line of text. A fraction, a matrix or
an integral with limits is a formula rather than a label, and is refused by name.

Maths lives *inside* a run of text rather than in a span of its own, because a label
reaches the page by two roads: wrapped into spans, or set as one bare run. Both are
measured by `TextMeasurer.measure` and written by the emitter, so reading `$...$` in
those two places makes it work in every kind.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

#: `$...$` in a line of text. Strict about its edges, because a dollar is also money
#: and a shell variable: no space just inside, nothing word-like just outside.
_MATHS: Final = re.compile(r"(?<![\w$\\])\$(?![\s,.;:!?)\]])([^$\n`]+)(?<!\s)\$(?![\w$({])")

#: `$5, or US$`: an amount and then words is money twice, not maths once.
_MONEY: Final = re.compile(r"\d\S*\s.*(?<![\\{A-Za-z])[A-Za-z]{2}")

_CODE: Final = re.compile(r"`[^`]+`")

_TOKEN: Final = re.compile(r"\\([A-Za-z]+)|\\([{}%$&#_ ,])|(.)", re.DOTALL)

#: How much smaller a script is than what it is attached to, and where it sits.
SCRIPT_SCALE: Final = 0.7
SUPERSCRIPT_RISE: Final = 0.36
SUBSCRIPT_DROP: Final = 0.18

#: The longest a formula may be, as written. Past it the dollars are text: maths does not
#: break across lines, and the parser recurses into braces.
MAX_LENGTH: Final = 200

#: Scripts nest once (`e^{x^2}`): a third level is too small to read.
MAX_SCRIPTS: Final = 2

_THIN: Final = "\u2009"
_OPERATOR_SPACE: Final = "\u2005"

#: `\\name` to the character it writes.
SYMBOLS: Final = {
    "alpha": "α",
    "beta": "β",
    "gamma": "γ",
    "delta": "δ",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "iota": "ι",
    "kappa": "κ",
    "lambda": "λ",
    "mu": "μ",
    "nu": "ν",
    "xi": "ξ",
    "pi": "π",
    "rho": "ρ",
    "sigma": "σ",
    "tau": "τ",
    "upsilon": "υ",
    "chi": "χ",
    "psi": "ψ",
    "omega": "ω",
    "Gamma": "Γ",
    "Delta": "Δ",
    "Theta": "Θ",
    "Lambda": "Λ",
    "Xi": "Ξ",
    "Pi": "Π",
    "Sigma": "Σ",
    "Upsilon": "Υ",
    "Phi": "Φ",
    "Psi": "Ψ",
    "Omega": "Ω",
    "epsilon": "ϵ",
    "varepsilon": "ε",
    "phi": "ϕ",
    "varphi": "φ",
    "vartheta": "ϑ",
    "infty": "∞",
    "partial": "∂",
    "nabla": "∇",
    "ell": "ℓ",
    "hbar": "ℏ",
    "emptyset": "∅",
    "sum": "∑",
    "prod": "∏",
    "int": "∫",
    "forall": "∀",
    "exists": "∃",
    "neg": "¬",
    "times": "×",
    "cdot": "⋅",
    "div": "÷",
    "pm": "±",
    "mp": "∓",
    "circ": "∘",
    "oplus": "⊕",
    "otimes": "⊗",
    "cup": "∪",
    "cap": "∩",
    "wedge": "∧",
    "land": "∧",
    "vee": "∨",
    "lor": "∨",
    "setminus": "∖",
    "leq": "≤",
    "le": "≤",
    "geq": "≥",
    "ge": "≥",
    "neq": "≠",
    "ne": "≠",
    "approx": "≈",
    "equiv": "≡",
    "sim": "∼",
    "simeq": "≃",
    "propto": "∝",
    "ll": "≪",
    "gg": "≫",
    "in": "∈",
    "notin": "∉",
    "subset": "⊂",
    "subseteq": "⊆",
    "supset": "⊃",
    "supseteq": "⊇",
    "perp": "⊥",
    "parallel": "∥",
    "mid": "∣",
    "to": "→",
    "gets": "←",
    "rightarrow": "→",
    "leftarrow": "←",
    "leftrightarrow": "↔",
    "mapsto": "↦",
    "Rightarrow": "⇒",
    "Leftarrow": "⇐",
    "Leftrightarrow": "⇔",
    "implies": "⇒",
    "iff": "⇔",
    "ldots": "…",
    "dots": "…",
    "cdots": "⋯",
    "prime": "′",
    "langle": "⟨",
    "rangle": "⟩",
    "lceil": "⌈",
    "rceil": "⌉",
    "lfloor": "⌊",
    "rfloor": "⌋",
    "top": "⊤",
    "bot": "⊥",
    "quad": "\u2003",
    "R": "ℝ",
    "N": "ℕ",
    "Z": "ℤ",
    "Q": "ℚ",
    "C": "ℂ",
}

#: Words set upright: `\\sin x`.
FUNCTIONS: Final = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sinh",
        "cosh",
        "tanh",
        "arcsin",
        "arccos",
        "arctan",
        "log",
        "ln",
        "lg",
        "exp",
        "max",
        "min",
        "sup",
        "inf",
        "lim",
        "arg",
        "det",
        "dim",
        "ker",
        "gcd",
        "Pr",
    }
)

#: Accents, as the combining mark that follows the letter.
ACCENTS: Final = {
    "hat": "\u0302",
    "bar": "\u0304",
    "tilde": "\u0303",
    "dot": "\u0307",
    "ddot": "\u0308",
    "vec": "\u20d7",
}

#: Commands whose braces hold a word or letters in another alphabet.
ALPHABETS: Final = frozenset({"text", "mathrm", "operatorname", "mathbb", "mathbf"})

#: Relations and binary operators: each has a space on both sides.
_RELATIONS: Final = frozenset("=<>≤≥≠≈≡∼≃∝≪≫∈∉⊂⊆⊃⊇⊥∥∣→←↔↦⇒⇐⇔:")
_BINARY: Final = frozenset("+−±∓×⋅÷∗∘⊕⊗∪∩∧∨∖")
_OPENERS: Final = frozenset("([{⟨⌈⌊,;¬")
_TYPED: Final = {"-": "−", "*": "∗", "'": "′"}

_DOUBLE_STRUCK: Final = {"C": "ℂ", "H": "ℍ", "N": "ℕ", "P": "ℙ", "Q": "ℚ", "R": "ℝ", "Z": "ℤ"}
_GREEK_VARIANTS: Final = "∂ϵϑϰϕϱϖ"

_SUPERSCRIPTS: Final = dict(zip("0123456789+−=()niT", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵀ", strict=True))
_SUBSCRIPTS: Final = dict(
    zip("0123456789+−=()aeoxhklmnpstijruv", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜᵢⱼᵣᵤᵥ", strict=True)
)


class MathsError(ValueError):
    """What is between the dollars is not maths this module can set.

    `command` is the TeX command that is not supported, or "" when the notation is
    merely malformed (an open brace, a script with nothing in it).
    """

    def __init__(self, message: str, command: str = "") -> None:
        super().__init__(message)
        self.command = command


@dataclass(frozen=True)
class Piece:
    """One run of a label: plain text, or maths at one size and height."""

    text: str
    maths: bool = False
    scale: float = 1.0
    """The size, as a share of the text's own."""

    shift: float = 0.0
    """How far below the baseline it sits, as a share of the text's size."""


@dataclass(frozen=True)
class _Atom:
    """One symbol before it is spaced and given its alphabet."""

    text: str
    scale: float
    shift: float
    level: int
    style: str = "italic"
    """`italic` for a variable, `upright` for a word, `bold` for `\\mathbf`."""


def pieces(text: str, *, bold: bool = False) -> tuple[Piece, ...]:
    """`text` split into plain runs and the maths between its dollars.

    Dollars that do not hold maths stay as they are: a stray one is a character an
    author meant, as a stray asterisk is.
    """
    return _pieces(text, bold) if "$" in text else (Piece(text),)


@lru_cache(maxsize=1024)
def _pieces(text: str, bold: bool) -> tuple[Piece, ...]:
    found: list[Piece] = []
    position = 0
    for start, end, atoms in _formulas(text):
        if start > position:
            found.append(Piece(text[position:start]))
        found.extend(_set(atoms, bold))
        position = end
    if position < len(text) or not found:
        found.append(Piece(text[position:]))
    return tuple(found)


def has_maths(text: str) -> bool:
    """Whether any of `text` is set as maths."""
    return any(piece.maths for piece in pieces(text))


def plain_maths(text: str) -> str:
    """`text` with its maths written in plain Unicode, for a title or a text drawing.

    `$x_1$` is `x₁`. A script with no Unicode form keeps its mark: `$x_{max}$` is
    `x_max`, and `$e^{a+b}$` is `e^(a+b)`.
    """
    if "$" not in text:
        return text
    out: list[str] = []
    position = 0
    for start, end, atoms in _formulas(text):
        out.append(text[position:start])
        out.append(_spelt(atoms))
        position = end
    out.append(text[position:])
    return "".join(out)


def words(text: str) -> list[str]:
    """`text.split()`, with the maths in it kept whole."""
    if "$" not in text:
        return text.split()
    out: list[str] = []
    position = 0
    glued = False  # the last word runs on into what follows
    for start, end, _ in _formulas(text):
        glued = _extend(out, text[position:start], glued)
        if glued:
            out[-1] += text[start:end]
        else:
            out.append(text[start:end])
        glued = True
        position = end
    _extend(out, text[position:], glued)
    return out


def around_maths(text: str, change: Callable[[str], str], keep: Callable[[str], str] = str) -> str:
    """`text` with `change` made to the words and only `keep` to each whole formula.

    For a kind that rewrites its words, in capitals or in bold: `\\theta` in capitals is
    another command, and asterisks inside the dollars break the maths.
    """
    out: list[str] = []
    position = 0
    for start, end, _ in _formulas(text) if "$" in text else ():
        out += [change(text[position:start]), keep(text[start:end])]
        position = end
    return "".join([*out, change(text[position:])])


def splits_maths(text: str, position: int) -> bool:
    """Whether breaking `text` before `position` would cut a formula in two."""
    return "$" in text and any(start < position < end for start, end, _ in _formulas(text))


def _extend(out: list[str], text: str, glued: bool) -> bool:
    """Add the words of `text`, the first one onto the last when nothing parts them."""
    if not text:
        return glued
    parts = text.split()
    if glued and parts and not text[0].isspace():
        out[-1] += parts.pop(0)
    out.extend(parts)
    return not text[-1].isspace()


def unsupported(text: str) -> MathsError | None:
    """Why some of `text` cannot be set, when it names a TeX command drawspec has not.

    Only a command is reported: it can be nothing but maths. Anything else malformed
    between two dollars is left as the characters it is.
    """
    if "$" not in text or "\\" not in text:
        return None
    for match in _MATHS.finditer(_CODE.sub("", text)):
        try:
            _parse(match.group(1))
        except MathsError as error:
            if error.command:
                return error
    return None


def _formulas(text: str) -> Iterator[tuple[int, int, tuple[_Atom, ...]]]:
    """Each stretch of maths in `text`: where it starts and ends, and its symbols."""
    position = 0
    while match := _MATHS.search(text, position):
        try:
            if _MONEY.match(match.group(1)):
                raise MathsError("an amount of money")
            atoms = _parse(match.group(1))
        except MathsError:
            position = match.start() + 1
            continue
        yield match.start(), match.end(), atoms
        position = match.end()


@lru_cache(maxsize=1024)
def _parse(source: str) -> tuple[_Atom, ...]:
    if len(source) > MAX_LENGTH:
        raise MathsError("too long for a label")
    signs = [match.group(0) for match in _TOKEN.finditer(source)]
    atoms, end = _group(signs, 0, 1.0, 0.0, 0)
    if end != len(signs):
        raise MathsError("a closing brace with no opening one")
    if not atoms:
        raise MathsError("nothing to set")
    return tuple(atoms)


def _group(
    signs: list[str], at: int, scale: float, shift: float, level: int
) -> tuple[list[_Atom], int]:
    """The symbols from `at` to the end, or to the brace that closes this group."""
    atoms: list[_Atom] = []
    while at < len(signs) and signs[at] != "}":
        sign = signs[at]
        if sign in "_^":
            if level == MAX_SCRIPTS:
                raise MathsError("scripts nested too deep to read")
            move = -SUPERSCRIPT_RISE if sign == "^" else SUBSCRIPT_DROP
            inner, at = _argument(
                signs, at + 1, scale * SCRIPT_SCALE, shift + move * scale, level + 1
            )
            atoms += inner
        else:
            inner, at = _argument(signs, at, scale, shift, level)
            atoms += inner
    return atoms, at


def _argument(
    signs: list[str], at: int, scale: float, shift: float, level: int
) -> tuple[list[_Atom], int]:
    """One symbol, or one braced group: what a script or an accent applies to."""
    while at < len(signs) and signs[at].isspace():
        at += 1
        if level == 0:
            return [], at
    if at >= len(signs) or signs[at] in "}_^":
        raise MathsError("a mark with nothing after it")
    sign = signs[at]
    if sign == "{":
        atoms, end = _group(signs, at + 1, scale, shift, level)
        if end >= len(signs):
            raise MathsError("an opening brace with no closing one")
        return atoms, end + 1

    def atom(text: str, style: str = "italic") -> _Atom:
        return _Atom(text, scale, shift, level, style)

    if len(sign) == 1:
        return [atom(_TYPED.get(sign, sign))], at + 1
    name = sign[1:]
    if not name.isalpha():
        return [atom(_THIN if name in " ," else name, "upright")], at + 1
    if name in SYMBOLS:
        return [atom(SYMBOLS[name])], at + 1
    if name in FUNCTIONS:
        return [atom(name, "upright")], at + 1
    if name in ACCENTS:
        under, end = _argument(signs, _skip(signs, at + 1), scale, shift, level)
        if len(under) != 1 or len(under[0].text) != 1:
            raise MathsError(f"\\{name} goes over one letter", f"\\{name}")
        return [atom(under[0].text + ACCENTS[name], under[0].style)], end
    if name in ALPHABETS:
        return _lettered(name, signs, _skip(signs, at + 1), atom("", "upright"))
    raise MathsError(f"\\{name} is not supported", f"\\{name}")


def _skip(signs: list[str], at: int) -> int:
    while at < len(signs) and signs[at].isspace():
        at += 1
    return at


def _lettered(name: str, signs: list[str], at: int, like: _Atom) -> tuple[list[_Atom], int]:
    """`\\text{max}`, `\\mathbb{R}`, `\\mathbf{x}`: the letters in the braces, as they are."""
    end = at + 1
    if at < len(signs) and signs[at] == "{":
        while end < len(signs) and signs[end] != "}":
            end += 1
        letters = "".join(signs[at + 1 : end])
        if end >= len(signs) or not letters or "\\" in letters or "{" in letters:
            raise MathsError(f"\\{name} takes plain letters", f"\\{name}")
        end += 1
    elif at < len(signs) and signs[at].isalnum():
        letters = signs[at]
    else:
        raise MathsError(f"\\{name} takes plain letters", f"\\{name}")
    style = "bold" if name == "mathbf" else "upright"
    if name == "mathbb":
        letters = "".join(_double_struck(letter) for letter in letters)
    letters = letters.replace(" ", "\u00a0")
    return [_Atom(letters, like.scale, like.shift, like.level, style)], end


def _set(atoms: tuple[_Atom, ...], bold: bool) -> list[Piece]:
    """The symbols spaced, in their alphabets, neighbours of one size joined."""
    out: list[Piece] = []
    for atom, before, after in _spaced(atoms):
        letters = _alphabet(atom.text, atom.style, bold)
        text = before + letters + after
        if out and (out[-1].scale, out[-1].shift) == (atom.scale, atom.shift):
            text = out.pop().text + text
        out.append(Piece(text, True, atom.scale, atom.shift))
    return out


def _spaced(atoms: tuple[_Atom, ...]) -> Iterator[tuple[_Atom, str, str]]:
    """Each symbol with the space before and after it, by TeX's rules in small.

    What an author typed as a space is not one: `$a+b$` and `$a + b$` come out the
    same. An operator with nothing on its left is a sign and gets none.
    """
    for index, atom in enumerate(atoms):
        last = atoms[index - 1] if index else None
        following = atoms[index + 1] if index + 1 < len(atoms) else None
        before = after = ""
        if atom.level == 0:
            operator = atom.text in _RELATIONS or atom.text in _BINARY
            unary = last is None or (
                last.level == 0
                and (last.text in _RELATIONS or last.text in _BINARY or last.text in _OPENERS)
            )
            if operator and following is not None and not unary:
                before = after = _OPERATOR_SPACE
            elif atom.text in ",;" and following is not None:
                after = _THIN
            elif atom.text in FUNCTIONS:
                before = _THIN if last is not None and last.text[-1].isalnum() else ""
                if following is not None and following.level == 0 and following.text[0].isalnum():
                    after = _THIN
            elif last is not None and last.level > 0 and _names_function(atoms, index):
                before = _THIN if atom.text[0].isalnum() else ""
        yield atom, before, after


def _names_function(atoms: tuple[_Atom, ...], index: int) -> bool:
    """Whether the script just before `index` hangs on a function: `\\log_2 n`."""
    while index and atoms[index - 1].level > 0:
        index -= 1
    return index > 0 and atoms[index - 1].text in FUNCTIONS


def _spelt(atoms: tuple[_Atom, ...]) -> str:
    """The symbols in plain Unicode, a script as script characters where they exist."""
    out: list[str] = []
    run: list[_Atom] = []

    def close() -> None:
        if not run:
            return
        up = run[0].shift < 0
        table = _SUPERSCRIPTS if up else _SUBSCRIPTS
        said = _nested(run)
        if all(character in table for character in said):
            out.append("".join(table[character] for character in said))
        else:
            mark = "^" if up else "_"
            out.append(f"{mark}{said}" if said.isalnum() else f"{mark}({said})")
        run.clear()

    for atom, before, after in _spaced(atoms):
        if atom.level:
            if run and atom.level == 1 and (atom.shift < 0) != (run[0].shift < 0):
                close()
            run.append(atom)
            continue
        close()
        out.append(" " if before else "")
        out.append(atom.text)
        out.append(" " if after else "")
    close()
    return unicodedata.normalize("NFC", "".join(out).replace("\u00a0", " ").replace(_THIN, " "))


def _nested(run: list[_Atom]) -> str:
    """One script's symbols, with a script inside it marked and bracketed: `a^(bc)`."""
    said = ""
    index = 0
    while index < len(run):
        if run[index].level == 1:
            said += run[index].text
            index += 1
            continue
        end = index
        while end < len(run) and run[end].level > 1 and run[end].shift == run[index].shift:
            end += 1
        inner = "".join(atom.text for atom in run[index:end])
        mark = "^" if run[index].shift < run[0].shift else "_"
        said += f"{mark}{inner}" if len(inner) == 1 else f"{mark}({inner})"
        index = end
    return said


def _alphabet(text: str, style: str, bold: bool) -> str:
    """`text` in the mathematical alphabet its style asks for.

    The alphabets are characters of their own (U+1D400 on), so a page without the
    bundled face still draws a variable slanted, from whichever maths font it has.
    """
    if style == "upright" and not bold:
        return text
    return "".join(_letter(character, style, bold or style == "bold") for character in text)


def _letter(character: str, style: str, bold: bool) -> str:
    italic = style == "italic"
    if "A" <= character <= "Z" or "a" <= character <= "z":
        if character == "h" and italic and not bold:
            return "ℎ"  # Planck's constant, which Unicode had first
        base = (0x1D468 if bold else 0x1D434) if italic else 0x1D400
        offset = ord(character) - (ord("A") if character <= "Z" else ord("a") - 26)
        return chr(base + offset)
    if "α" <= character <= "ω" or character in _GREEK_VARIANTS[1:]:
        base = (0x1D736 if bold else 0x1D6FC) if italic else 0x1D6C2
        variant = _GREEK_VARIANTS.find(character)
        offset = 25 + variant if variant >= 0 else ord(character) - ord("α")
        return chr(base + offset)
    if bold and "Α" <= character <= "Ω":
        return chr(0x1D6A8 + ord(character) - ord("Α"))
    if bold and "0" <= character <= "9":
        return chr(0x1D7CE + ord(character) - ord("0"))
    return character


def _double_struck(letter: str) -> str:
    if letter in _DOUBLE_STRUCK:
        return _DOUBLE_STRUCK[letter]
    if "A" <= letter <= "Z":
        return chr(0x1D538 + ord(letter) - ord("A"))
    if "a" <= letter <= "z":
        return chr(0x1D552 + ord(letter) - ord("a"))
    raise MathsError("\\mathbb takes plain letters", "\\mathbb")


__all__ = [
    "MathsError",
    "Piece",
    "around_maths",
    "has_maths",
    "pieces",
    "plain_maths",
    "splits_maths",
    "unsupported",
    "words",
]
