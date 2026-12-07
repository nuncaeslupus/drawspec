"""The `chat` kind: its checks, refusals and the parse into a `Document`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from drawspec.schema._checks import _listed, _optional_number, _pointer
from drawspec.schema._constants import CHAT_BUTTON_MAX, CHAT_REACTION_MAX, CHAT_WORDS_MAX
from drawspec.schema._model import ChatPerson, ChatRow, Document, Violation
from drawspec.schema.kind_balloons import _words

#: The fields that make a row one kind of row; a row has exactly one of them.
ROW_KINDS: Final = ("from", "date", "note", "unread", "typing")

#: What a message's own fields are: refused on any other row.
MESSAGE_FIELDS: Final = (
    "text",
    "time",
    "status",
    "reply",
    "reactions",
    "buttons",
    "edited",
    "forwarded",
    "deleted",
)

#: The most words in a system note: one line or two, centred.
NOTE_WORDS_MAX: Final = 20

#: Why a chat has no place for a field an author may reach for.
CHAT_REFUSED: Final = {
    "app": (
        "drawspec draws the family, not someone else's product: `style` is `bubbles` or "
        "`flat`, `scheme` picks the colours"
    ),
    "logo": "no app logos: the header carries a `name` and a `subtitle`",
    "statusbar": "no status bar, carrier or battery: the chat is the figure",
    "status_bar": "no status bar, carrier or battery: the chat is the figure",
    "font": "one font from the theme: stress a word with **bold** or `*italic*`",
    "colour": "colours come from `scheme` (and `colors: mono` for black and white)",
    "color": "colours come from `scheme` (and `colors: mono` for black and white)",
    "edges": "a chat is read top to bottom: a reply quotes with `reply`",
}

#: What only a row refuses.
CHAT_ROW_REFUSED: Final = {
    "x": "placement follows from the order and the side: mine right, theirs left",
    "y": "placement follows from the order and the side: mine right, theirs left",
    "width": "a bubble hugs its text, up to three quarters of the column",
    "colour": "colours come from the document's `scheme`, not from a message",
    "color": "colours come from the document's `scheme`, not from a message",
    "image": (
        "no pictures in drawspec: say what was sent in the text (`📷 Photo`), or in a `note`"
    ),
    "attachment": "no files or media yet: say what was sent in the text (`📎 report.pdf`)",
    "sticker": "no stickers: one to three emoji alone are drawn large instead",
    "voice": "no voice notes: say it in the text (`🎤 0:14`)",
    "thread": "a thread is another screen: say it in a `note` (`3 replies`)",
    "by": "a message is sent by `from`: the id of one of the `people`",
}


def _chat_refusal(violation: Violation) -> Violation:
    """A structural refusal in a chat, told what this kind means by it."""
    name = violation.pointer.split("/")[-1]
    if "is not" in violation.message and "field" in violation.message:
        if "/messages/" in violation.pointer and name in CHAT_ROW_REFUSED:
            return Violation(violation.pointer, f"{name!r}: {CHAT_ROW_REFUSED[name]}.")
        if name in CHAT_REFUSED:
            return Violation(violation.pointer, f"{name!r}: {CHAT_REFUSED[name]}.")
    return violation


def _people(document: Mapping[str, Any], found: list[Violation]) -> list[str]:
    known: list[str] = []
    for index, person in enumerate(_listed(document, "people")):
        identifier = person.get("id") if isinstance(person, dict) else None
        if not isinstance(identifier, str):
            continue
        if not identifier.strip():
            found.append(Violation(_pointer("people", index, "id"), "a person id cannot be empty."))
        elif identifier in known:
            found.append(
                Violation(_pointer("people", index, "id"), f"duplicate person id {identifier!r}")
            )
        else:
            known.append(identifier)
        initials = person.get("initials")
        if isinstance(initials, str) and not 1 <= len(initials) <= 2:
            found.append(
                Violation(
                    _pointer("people", index, "initials"),
                    "initials are one or two letters, drawn in the avatar's circle.",
                )
            )
    return known


def _me(document: Mapping[str, Any], known: list[str]) -> str:
    me = document.get("me")
    if isinstance(me, str):
        return me
    return "me" if "me" in known else ""


def _chat_violations(document: Mapping[str, Any]) -> list[Violation]:
    """Row kinds, senders, replies and the rules on mine and theirs."""
    found: list[Violation] = []
    known = _people(document, found)
    me = document.get("me")
    if isinstance(me, str) and me not in known:
        found.append(
            Violation("/me", f"{me!r} is not one of the `people` ({', '.join(map(repr, known))}).")
        )
    mine = _me(document, known)
    flat = document.get("style") == "flat"
    for name in ("tails", "frame"):
        if flat and name in document:
            found.append(
                Violation(
                    f"/{name}",
                    f"a `flat` chat has no bubbles and no phone: leave `{name}` out, or use "
                    "`style: bubbles`.",
                )
            )
    mono = document.get("colors") == "mono"
    for name in ("scheme", "fill"):
        if mono and name in document:
            found.append(
                Violation(
                    f"/{name}",
                    f"`colors: mono` is black on white: `{name}` has nothing to colour. Leave "
                    "one of them out.",
                )
            )
    rows = [row if isinstance(row, dict) else {} for row in _listed(document, "messages")]
    messages = 0
    for index, row in enumerate(rows):
        here = _pointer("messages", index)
        kinds = [name for name in ROW_KINDS if name in row]
        if len(kinds) != 1:
            found.append(
                Violation(
                    here,
                    "a row is one of: a message (`from` and `text`), a `date`, a `note`, an "
                    f"`unread` band or `typing`; this one has {' and '.join(kinds) or 'none'}.",
                )
            )
            continue
        kind = kinds[0]
        if kind != "from":
            for name in MESSAGE_FIELDS:
                if name in row:
                    found.append(
                        Violation(
                            f"{here}/{name}",
                            f"`{name}` belongs to a message, not a `{kind}` row: leave it out.",
                        )
                    )
        if kind in ("date", "note") and isinstance(row[kind], str) and not row[kind].strip():
            found.append(Violation(f"{here}/{kind}", f"an empty `{kind}` says nothing."))
        if kind == "note" and isinstance(row["note"], str) and _words(row["note"]) > NOTE_WORDS_MAX:
            found.append(
                Violation(
                    f"{here}/note",
                    f"a system note is a line or two: past {NOTE_WORDS_MAX} words, make it a "
                    "message.",
                )
            )
        if kind == "unread" and isinstance(row["unread"], int) and row["unread"] < 1:
            found.append(Violation(f"{here}/unread", "an unread band counts 1 or more."))
        if kind in ("from", "typing"):
            sender = row[kind]
            if isinstance(sender, str) and sender not in known:
                found.append(
                    Violation(
                        f"{here}/{kind}",
                        f"{sender!r} is not one of the `people` ({', '.join(map(repr, known))}).",
                    )
                )
        if kind == "typing" and index != len(rows) - 1:
            found.append(
                Violation(
                    f"{here}/typing",
                    "someone is typing now, after everything said: put `typing` last.",
                )
            )
        if kind != "from":
            continue
        messages += 1
        text = row.get("text")
        if row.get("deleted"):
            if text is not None:
                found.append(
                    Violation(
                        f"{here}/text",
                        "a deleted message shows `This message was deleted`: leave `text` out.",
                    )
                )
        elif not isinstance(text, str) or not text.strip():
            found.append(Violation(f"{here}/text", "a message needs its `text`."))
        elif _words(text) > CHAT_WORDS_MAX:
            found.append(
                Violation(
                    f"{here}/text",
                    f"{_words(text)} words in one message: past {CHAT_WORDS_MAX} it is a "
                    "letter. Split it into messages.",
                )
            )
        sender = row.get("from")
        theirs = sender != mine or not mine
        if "status" in row and theirs:
            found.append(
                Violation(
                    f"{here}/status",
                    "ticks show on my own messages only: the sender sees them. Leave `status` "
                    "out, or set the document's `me`.",
                )
            )
        if "buttons" in row and not theirs:
            found.append(
                Violation(
                    f"{here}/buttons",
                    "quick replies are offered to me, under someone else's message (a bot's): "
                    "move them, or send my answer as a message.",
                )
            )
        for name, most in (("reactions", CHAT_REACTION_MAX), ("buttons", CHAT_BUTTON_MAX)):
            listed = row.get(name)
            if isinstance(listed, list):
                if len(listed) > most:
                    found.append(
                        Violation(
                            f"{here}/{name}",
                            f"{len(listed)} {name}: at most {most} fit under one message.",
                        )
                    )
                for position, value in enumerate(listed):
                    if isinstance(value, str) and not value.strip():
                        found.append(
                            Violation(f"{here}/{name}/{position}", f"an empty entry in `{name}`.")
                        )
        reply = row.get("reply")
        if isinstance(reply, int) and not isinstance(reply, bool) and not 1 <= reply < messages:
            found.append(
                Violation(
                    f"{here}/reply",
                    f"`reply` {reply} names no earlier message: messages are counted from 1, "
                    f"and this is message {messages}.",
                )
            )
        if reply is not None and row.get("deleted"):
            found.append(
                Violation(f"{here}/reply", "a deleted message quotes nothing: leave `reply` out.")
            )
    return found


def _row(row: Mapping[str, Any]) -> ChatRow:
    if "from" in row:
        return ChatRow(
            kind="message",
            text=str(row.get("text", "")),
            sender=str(row["from"]),
            time=str(row.get("time", "")),
            status=str(row.get("status", "")),
            reply=int(row.get("reply", 0)),
            reactions=tuple(str(value) for value in row.get("reactions", ())),
            buttons=tuple(str(value) for value in row.get("buttons", ())),
            edited=bool(row.get("edited", False)),
            forwarded=bool(row.get("forwarded", False)),
            deleted=bool(row.get("deleted", False)),
        )
    if "typing" in row:
        return ChatRow(kind="typing", sender=str(row["typing"]))
    if "unread" in row:
        return ChatRow(kind="unread", unread=int(row["unread"]))
    kind = "date" if "date" in row else "note"
    return ChatRow(kind=kind, text=str(row[kind]))


def _initials(name: str) -> str:
    words = [word for word in name.split() if word[:1].isalnum()]
    if not words:
        return name[:1].upper()
    if len(words) == 1:
        return words[0][:1].upper()
    return (words[0][:1] + words[-1][:1]).upper()


def _chat_document(document: Mapping[str, Any]) -> Document:
    """A chat: its people, its rows in order, and the look."""
    people = tuple(
        ChatPerson(
            id=person["id"],
            name=person["name"],
            initials=str(person.get("initials") or _initials(person["name"])),
            bot=bool(person.get("bot", False)),
        )
        for person in document["people"]
    )
    header = document.get("header")
    style = str(document.get("style", "bubbles"))
    return Document(
        kind=str(document["kind"]),
        title=str(document.get("title", "")),
        description=str(document.get("description", "")),
        caption=str(document.get("caption", "")),
        width=_optional_number(document.get("width")),
        height=_optional_number(document.get("height")),
        height_binding=bool(document.get("height_binding", False)),
        theme=str(document.get("theme", "")),
        chat_people=people,
        chat_rows=tuple(_row(row) for row in document["messages"]),
        chat_me=_me(document, [person.id for person in people]),
        chat_style=style,
        chat_tails=str(document.get("tails", "none")),
        chat_colors=str(document.get("colors", "color")),
        chat_scheme=str(document.get("scheme", "blue")),
        chat_fill=str(document.get("fill", "tint")),
        chat_names=str(document.get("names", "auto")),
        chat_avatars=str(document.get("avatars", "auto")),
        chat_header=(str(header["name"]), str(header.get("subtitle", "")))
        if isinstance(header, dict)
        else None,
        chat_composer=str(document.get("composer", "")),
        chat_draft=str(document.get("draft", "")),
        chat_frame=str(document.get("frame", "phone" if style == "bubbles" else "none")),
        chat_screen=str(document.get("screen", "narrow")),
    )
