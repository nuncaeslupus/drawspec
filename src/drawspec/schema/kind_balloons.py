"""The `balloons` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import _is_number, _listed, _optional_number, _pointer
from drawspec.schema._constants import BALLOON_WORDS_MAX
from drawspec.schema._model import Balloon, BalloonSpeaker, Document, Violation

#: Why a balloons drawing has no place for a field an author may reach for, wherever it is.
BALLOONS_REFUSED: Final = {
    "edges": "a balloon is related to a speaker by its tail: `by` names the speaker",
    "font": (
        "lettering craft is out of scope: one font from the theme, in three sizes "
        "(`size`: `small`, `normal`, `large`)"
    ),
    "font_size": "the text takes one of three sizes: `size` is `small`, `normal` or `large`",
    "letter_spacing": "lettering craft is out of scope: one font from the theme",
    "underline": "stress a word with **bold** or `*italic*`; lettering craft is out of scope",
    "colour": "the page's ink strokes every balloon: colour carries no meaning here",
    "color": "the page's ink strokes every balloon: colour carries no meaning here",
    "sfx": (
        "sound effects are never in balloons: they are drawn as part of the artwork, "
        "which drawspec does not draw. Say the sound in a `caption` balloon"
    ),
    "sound": (
        "sound effects are never in balloons: say the sound in a `caption` balloon, or leave it out"
    ),
}

#: What only a balloon refuses: placement and the shape the document owns.
BALLOON_ENTRY_REFUSED: Final = {
    "x": "placement follows from the order written and the speaker's column",
    "y": "placement follows from the order written and the speaker's column",
    "width": "the text decides the size: `aspect` sets the proportions, `size` the type",
    "height": "the text decides the size: `aspect` sets the proportions, `size` the type",
    "angle": (
        "tails follow from the speaker; `tail` chooses `straight`, `curved`, `snake`, `bolt` or "
        "`none`"
    ),
    "tail_angle": (
        "tails follow from the speaker; `tail` chooses `straight`, `curved`, `snake`, `bolt` or "
        "`none`"
    ),
    "roundness": (
        "one balloon shape per document, as lettering stays consistent through a book: "
        "put `roundness` (or a `style`) on the document"
    ),
    "corners": "one corner style per document: put `corners` on the document",
    "style": "one balloon shape per document: put `style` on the document",
    "padding": "one padding per document: put `padding` on the document",
    "case": "one case per document: put `case` on the document",
    "name": "a balloon is said by a speaker (`by`); name speakers in `speakers`",
    "speaker": "name the speaker in `by`, with the `id` of one of the document's `speakers`",
}


def _balloons_refusal(violation: Violation) -> Violation:
    """A structural refusal in a balloons drawing, told what this kind means by it."""
    name = violation.pointer.split("/")[-1]
    unknown = "is not" in violation.message and "field" in violation.message
    if unknown:
        if "/balloons/" in violation.pointer and name in BALLOON_ENTRY_REFUSED:
            return Violation(violation.pointer, f"{name!r}: {BALLOON_ENTRY_REFUSED[name]}.")
        if name in BALLOONS_REFUSED:
            return Violation(violation.pointer, f"{name!r}: {BALLOONS_REFUSED[name]}.")
    if violation.pointer == "/balloons" and "needs at least" in violation.message:
        return Violation(violation.pointer, "a balloons drawing needs at least one balloon.")
    return violation


def _words(text: str) -> int:
    # Markers, not letters: an asterisk inside a word (`a*b*c`) stays literal, as the parser has it.
    # Markers are dropped, not spaced, so `*hello*,` stays one word.
    marked = text.replace("**", "").replace("`", "")
    return len(re.sub(r"(?<!\w)\*|\*(?!\w)", "", marked).split())


def _balloons_violations(document: Mapping[str, Any]) -> list[Violation]:
    """Speakers, tails, joins and butts: each rule a field table cannot say."""
    found: list[Violation] = []
    speakers = _listed(document, "speakers")
    known: dict[str, int] = {}
    for index, speaker in enumerate(speakers):
        identifier = speaker.get("id") if isinstance(speaker, dict) else None
        if not isinstance(identifier, str):
            continue
        if not identifier:
            found.append(
                Violation(_pointer("speakers", index, "id"), "a speaker id cannot be empty.")
            )
            continue
        if identifier in known:
            found.append(
                Violation(_pointer("speakers", index, "id"), f"duplicate speaker id {identifier!r}")
            )
        else:
            known[identifier] = index
    if document.get("figures") and not speakers:
        found.append(
            Violation(
                "/figures",
                "there are no speakers to draw as figures: name them in `speakers`, or leave "
                "`figures` out.",
            )
        )
    roundness: Any = document.get("roundness")
    if _is_number(roundness) and not 0 <= roundness <= 1:
        found.append(
            Violation(
                "/roundness",
                f"a roundness of {roundness} is outside 0 to 1: 1 is an ellipse, 0 a "
                "rectangle with small corners.",
            )
        )

    if (
        _is_number(roundness)
        and 0 <= roundness <= 1
        and document.get("corners") in ("notched", "square")
    ):
        found.append(
            Violation(
                "/roundness",
                "`roundness` shapes round corners: with `corners` `notched` or `square` it has no "
                "effect. "
                "Leave one of them out.",
            )
        )

    balloons = _listed(document, "balloons")
    entries = [entry if isinstance(entry, dict) else {} for entry in balloons]
    has_caption = any(entry.get("type") == "caption" for entry in entries)
    first_voice = next(
        (index for index, entry in enumerate(entries) if entry.get("type") != "caption"), -1
    )
    last_voice = max(
        (index for index, entry in enumerate(entries) if entry.get("type") != "caption"),
        default=-1,
    )
    gridded = not speakers and all(
        entry.get("tail") == "none" and entry.get("from") is None
        for entry in entries
        if entry.get("type") != "caption"
    )
    group_side: object = None  # the `butted` side declared so far in a joined chain
    for index, entry in enumerate(entries):
        here = _pointer("balloons", index)
        kind = entry.get("type", "speech")
        by, source = entry.get("by"), entry.get("from")
        text = entry.get("text")
        if isinstance(text, str):
            if not text.strip():
                found.append(Violation(f"{here}/text", "a balloon with no words says nothing."))
            elif _words(text) > BALLOON_WORDS_MAX:
                found.append(
                    Violation(
                        f"{here}/text",
                        f"{_words(text)} words in one balloon: past {BALLOON_WORDS_MAX} it is "
                        "a paragraph. Split it into balloons.",
                    )
                )
        if by is not None and source is not None:
            found.append(
                Violation(
                    f"{here}/from",
                    "`by` and `from` together: a tail has one end. Name a speaker with `by`, "
                    "or an off-panel voice with `from`.",
                )
            )
        if isinstance(by, str) and by not in known:
            found.append(
                Violation(
                    f"{here}/by",
                    f"{by!r} is not a speaker: name it in `speakers` "
                    f"({', '.join(map(repr, known)) or 'there are none'}).",
                )
            )
        tail = entry.get("tail")
        if kind == "caption":
            if tail in ("straight", "curved", "snake", "bolt"):
                found.append(
                    Violation(
                        f"{here}/tail",
                        "a caption is a narrator, with no tail: leave `tail` out or say "
                        "`none`. A balloon with a tail is a `speech` or a `thought`.",
                    )
                )
            for name in ("by", "from", "label"):
                if name in entry:
                    found.append(
                        Violation(
                            f"{here}/{name}",
                            "a caption has no label: put the words in its text."
                            if name == "label"
                            else "a caption is a narrator, placed in the top-left corner and "
                            "not aimed: leave it out, or make this balloon a `speech`.",
                        )
                    )
        elif kind == "thought" and tail in ("curved", "snake", "bolt"):
            found.append(
                Violation(
                    f"{here}/tail",
                    "a thought's trail is circles: it cannot be `curved`, `snake` or `bolt`. Use "
                    "`none` to leave the circles out.",
                )
            )
        if kind != "caption" and tail != "none" and by is None and source is None:
            found.append(
                Violation(
                    here,
                    "a balloon with no `by` and no `from` has no one to aim a tail at: name "
                    'a speaker, say where the voice comes from, or set `"tail": "none"`.',
                )
            )
        elif kind in ("radio", "weak") and tail in ("curved", "snake", "bolt"):
            found.append(
                Violation(
                    f"{here}/tail",
                    f"a {kind} balloon draws its own tail "
                    f"({'a plain bolt' if kind == 'radio' else 'a wavy wedge'}): "
                    "`curved`, `snake` and `bolt` are refused. Leave `tail` out, or say "
                    "`straight` or `none`.",
                )
            )
        if entry.get("joined"):
            previous = entries[index - 1] if index else None
            if previous is None:
                found.append(
                    Violation(
                        f"{here}/joined",
                        "the first balloon has nothing to be joined to: leave `joined` out.",
                    )
                )
            elif kind == "caption" or previous.get("type") == "caption":
                found.append(
                    Violation(
                        f"{here}/joined",
                        "a caption is not joined to a balloon: leave `joined` out.",
                    )
                )
            elif (
                previous.get("by") != by
                or previous.get("from") != source
                or (by is None and source is None)
            ):
                found.append(
                    Violation(
                        f"{here}/joined",
                        "a neck joins one speaker's beats: the previous balloon must have "
                        "the same `by` (or `from`). Leave `joined` out.",
                    )
                )
            elif (
                entry.get("butted") is not None
                and group_side is not None
                and entry.get("butted") != group_side
            ):
                found.append(
                    Violation(
                        f"{here}/butted",
                        "joined balloons sit together, against one edge of the frame: give "
                        "them the same `butted` side, or leave it out of one.",
                    )
                )
        butted = entry.get("butted")
        if not entry.get("joined") or group_side is None:
            group_side = butted
        if butted is not None:
            if gridded and kind != "caption":
                found.append(
                    Violation(
                        f"{here}/butted",
                        "balloons with no tails and no speakers are laid out in a grid, with "
                        "no frame edge to butt against: leave `butted` out, or give a balloon "
                        "a tail.",
                    )
                )
            elif butted == source:
                found.append(
                    Violation(
                        f"{here}/butted",
                        f"butted {butted!r} on the side the voice comes from: the tail would "
                        "run along the frame. Butt it on another side.",
                    )
                )
            elif butted == "top" and kind != "caption" and (index != first_voice or has_caption):
                found.append(
                    Violation(
                        f"{here}/butted",
                        "only the first balloon can sit against the top, and not when the "
                        "captions hold the top-left corner: butt it left or right.",
                    )
                )
            elif butted == "top" and kind == "caption" and index != 0:
                found.append(
                    Violation(
                        f"{here}/butted",
                        "only the first caption sits against the top: the others stack under it.",
                    )
                )
            elif butted == "bottom" and (index != last_voice or speakers or kind == "caption"):
                found.append(
                    Violation(
                        f"{here}/butted",
                        "`bottom` is for the last balloon of a drawing with no speakers: the "
                        "speakers stand on the base line. Butt it left or right.",
                    )
                )
    return found


def _balloons_document(document: Mapping[str, Any]) -> Document:
    """A balloons drawing: its speakers, its balloons in reading order, and the one look."""

    def tintin_default(tintin: str, otherwise: str) -> str:
        return tintin if document.get("style") == "tintin" else otherwise

    return Document(
        kind=str(document["kind"]),
        title=str(document.get("title", "")),
        description=str(document.get("description", "")),
        caption=str(document.get("caption", "")),
        width=_optional_number(document.get("width")),
        height=_optional_number(document.get("height")),
        height_binding=bool(document.get("height_binding", False)),
        theme=str(document.get("theme", "")),
        balloon_figures=bool(document.get("figures", False)),
        balloon_frame=bool(document.get("frame", False)),
        balloon_style=str(document.get("style", "oval")),
        balloon_roundness=_optional_number(document.get("roundness")),
        balloon_corners=str(
            document.get("corners")
            or ("round" if document.get("roundness") is not None else None)
            or tintin_default("notched", "round")
        ),
        balloon_trail=str(document.get("trail", "apart")),
        balloon_case=str(document.get("case") or tintin_default("upper", "as-written")),
        balloon_padding=str(document.get("padding", "normal")),
        balloon_speakers=tuple(
            BalloonSpeaker(id=speaker["id"], name=speaker["name"])
            for speaker in document.get("speakers", [])
        ),
        balloon_items=tuple(
            Balloon(
                text=str(entry["text"]),
                type=str(entry.get("type", "speech")),
                by=str(entry.get("by", "")),
                source=str(entry.get("from", "")),
                size=str(entry.get("size", "normal")),
                aspect=str(entry.get("aspect", "wide")),
                tail=str(entry.get("tail") or tintin_default("bolt", "curved")),
                joined=bool(entry.get("joined", False)),
                butted=str(entry.get("butted", "")),
                label=str(entry.get("label", "")),
            )
            for entry in document["balloons"]
        ),
    )
