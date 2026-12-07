"""The `chat` kind: a messaging-app conversation, read top to bottom.

A layout family of its own, and the simplest: one column, rows in the order written.

**The side says who.** My messages (the document's `me`) sit on the right, everyone
else's on the left, so no tail has to point anywhere. Consecutive messages from one
person are a group: close together, with a larger gap between groups, and the
corners on the sender's side that face a neighbour drawn small, so a group reads as
one column (Messenger's 18 / 4 px). A tail, when asked for, hooks out of the group's
first or last bubble at the square corner it leaves.

**A bubble hugs its text.** The text is wrapped at three quarters of the column and
the bubble shrunk to the longest line; the time and the ticks sit on the last line
when they fit beside it, WhatsApp's trick, and on a line of their own when not.

**The frame is a picture of a phone, and its corners are concentric.** Anything that
sits near a rounded corner (the header, the composer) is inset so that its own radius
is the frame's less the inset, so the two curves run parallel.

**Colour is a scheme, or none.** In `color` the chat is a self-contained picture with
its own background and dark text, whatever the page; `mono` is the page's own ink,
outlines and a light wash of it, for print.
"""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass, field
from typing import Final

from drawspec.charts import FURNITURE_ROLE
from drawspec.errors import FitError
from drawspec.scene import (
    Ellipse,
    Item,
    Path,
    Polygon,
    Primitive,
    Scene,
    TextLine,
    TextRun,
    TextSpan,
    tag_since,
)
from drawspec.schema import ChatPerson, ChatRow, Document
from drawspec.text.measure import TextMeasurer
from drawspec.text.wrap import TextBlock, wrap
from drawspec.textgrid import caption_lines, cells, finished, label_lines, too_wide, wrapped
from drawspec.theme import ChatStyle, Theme

Point = tuple[float, float]

#: The column's width, in body sizes: a phone (about 330 px) or a desktop window.
SCREEN: Final = {"narrow": 30.0, "wide": 52.0}

#: A bubble is at most this share of the column, as every app has it.
BUBBLE_SHARE: Final = 0.75

#: Corner radius of a bubble, and of the corners inside a group, in body sizes.
RADIUS: Final = 1.2
INNER_RADIUS: Final = 0.35

#: A tail's reach out of the bubble and its height down (or up) the side, in body sizes.
TAIL_REACH: Final = 0.75
TAIL_DROP: Final = 1.1

#: The room inside a bubble, round its text.
PAD_X: Final = 0.75
PAD_Y: Final = 0.45

#: Gaps between bubbles of one group, and between groups and rows.
GROUP_GAP: Final = 0.2
ROW_GAP: Final = 0.8

#: The phone's outer padding, the composer's height and inset; the frame's radius is
#: the composer's half height plus its inset, so the two curves are concentric.
SIDE: Final = 0.9
COMPOSER: Final = 3.3
INSET: Final = 0.9
HEADER: Final = 4.4

#: An avatar's diameter, and the gap between it and its bubbles.
AVATAR: Final = 2.6
AVATAR_GAP: Final = 0.5

#: How large one to three emoji alone are drawn, in body sizes.
BIG_EMOJI: Final = 2.6


@dataclass
class _Look:
    """The paints a chat uses: explicit colours from the theme's `[chat]`, or the page's ink."""

    mono: bool
    style: ChatStyle = field(default_factory=ChatStyle)
    background: str = ""
    mine: str = ""
    strong: str = ""
    tick: str = ""
    solid: bool = False

    def text(self, mine: bool) -> str:
        if self.mono:
            return ""
        return self.style.paper if mine and self.solid else self.style.ink

    def quiet(self, mine: bool) -> tuple[str, float]:
        """The paint and opacity of times, notes and other secondary words."""
        if self.mono:
            return "", 0.6
        if mine and self.solid:
            return self.style.paper, 0.8
        return self.style.grey, 1.0


@dataclass
class _Canvas:
    """What is drawn so far, and the tools to draw it."""

    theme: Theme
    measurer: TextMeasurer
    look: _Look
    flat: bool
    body: float
    width: float
    primitives: list[Primitive] = field(default_factory=list)

    @property
    def stroke(self) -> str:
        return self.theme.balloons.stroke

    @property
    def c(self) -> ChatStyle:
        return self.theme.chat

    def size(self, level: str) -> float:
        return float(self.theme.scale[level])

    def measure(self, text: str, level: str = "body", weight: str = "normal") -> float:
        return float(self.measurer.measure(text, "sans", self.size(level), weight).width)

    def fill(self, points: list[Point], colour: str, opacity: float = 1.0) -> None:
        """A filled shape with no outline."""
        self.primitives.append(
            Polygon(
                FURNITURE_ROLE,
                points=tuple(points),
                fill="solid",
                fill_colour=colour,
                fill_opacity=opacity,
                region=True,
            )
        )

    def outline(self, points: list[Point], wash: float = 0.0) -> None:
        """A shape in the page's ink, washed with it when `wash` is above zero.

        The line is a closed path, not a polygon: a bubble or a pill is an outline round
        a message's words, and the times and names set smaller inside it are furniture.
        """
        if wash:
            self.fill(points, "currentColor", wash)
        self.primitives.append(Path(self.stroke, points=tuple(points), closed=True))

    def hairline(self, x0: float, x1: float, y: float, colour: str = "") -> None:
        colour = colour or self.look.style.line
        if self.look.mono:
            self.primitives.append(Path(self.stroke, points=((x0, y), (x1, y))))
        else:
            self.fill(_box(x0, y - 0.5, x1 - x0, 1.0), colour)

    def words(
        self,
        text: str,
        x: float,
        y: float,
        *,
        level: str = "body",
        weight: str = "normal",
        anchor: str = "start",
        paint: str = "",
        opacity: float = 1.0,
        italic: bool = False,
    ) -> None:
        """One line of plain words with its baseline at `y`."""
        self.primitives.append(
            TextLine(
                FURNITURE_ROLE,
                x=x,
                y=y,
                spans=(TextSpan(text=text, weight=weight, style="italic" if italic else "normal"),),
                level=level,
                anchor=anchor,
                paint=paint,
                opacity=opacity,
            )
        )

    def block(
        self,
        block: TextBlock,
        x: float,
        top: float,
        *,
        level: str = "body",
        paint: str = "",
        opacity: float = 1.0,
        italic: bool = False,
    ) -> None:
        """A wrapped block, left-aligned at `x`, from `top` down."""
        for index, line in enumerate(block.lines):
            spans = tuple(
                TextSpan(
                    text=span.text,
                    font=span.font,
                    weight=span.weight,
                    style="italic" if italic and span.font != "mono" else span.style,
                )
                for span in line.spans
                if span.text
            )
            if spans:
                self.primitives.append(
                    TextLine(
                        FURNITURE_ROLE,
                        x=x,
                        y=top + block.baseline(index),
                        spans=spans,
                        level=level,
                        anchor="start",
                        paint=paint,
                        opacity=opacity,
                    )
                )

    def wrap(self, text: str, room: float, pointer: str, level: str = "body") -> TextBlock:
        try:
            return wrap(
                text,
                max(room, 1.0),
                self.measurer,
                theme=self.theme,
                level=level,
                lead=False,
                italic=True,
            )
        except FitError as error:
            raise FitError(
                f"{error} A chat column is {self.width:.0f} wide: break the word, or use "
                "`screen: wide`.",
                pointer=pointer,
            ) from error

    def baseline(self, top: float, level: str) -> float:
        """The baseline of one line of `level` whose box starts at `top`."""
        size = self.size(level)
        return top + size * 0.95


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------


def _r(value: float) -> float:
    return round(value, 2)


def _sin(x: float) -> float:
    # Rounded, as `balloons` does, so CPython and Pyodide draw the same digits.
    return round(math.sin(x), 12)


def _cos(x: float) -> float:
    return round(math.cos(x), 12)


def _box(x: float, y: float, w: float, h: float) -> list[Point]:
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def _arc(cx: float, cy: float, r: float, start: float, end: float, steps: int = 6) -> list[Point]:
    """Points on a circle from angle `start` to `end` (degrees, y down)."""
    return [
        (
            _r(cx + r * _cos(math.radians(start + (end - start) * i / steps))),
            _r(cy + r * _sin(math.radians(start + (end - start) * i / steps))),
        )
        for i in range(steps + 1)
    ]


def _quad(p: Point, c: Point, q: Point, steps: int = 6) -> list[Point]:
    """A quadratic curve from `p` to `q` with control `c`, without its first point."""
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        out.append(
            (
                _r((1 - t) ** 2 * p[0] + 2 * (1 - t) * t * c[0] + t * t * q[0]),
                _r((1 - t) ** 2 * p[1] + 2 * (1 - t) * t * c[1] + t * t * q[1]),
            )
        )
    return out


def rounded(
    x: float, y: float, w: float, h: float, radii: tuple[float, float, float, float]
) -> list[Point]:
    """A box with its own radius at each corner: top-left, top-right, bottom-right, bottom-left."""
    tl, tr, br, bl = (min(r, w / 2, h / 2) for r in radii)
    points: list[Point] = []
    points += _arc(x + tl, y + tl, tl, 180, 270) if tl else [(x, y)]
    points += _arc(x + w - tr, y + tr, tr, 270, 360) if tr else [(x + w, y)]
    points += _arc(x + w - br, y + h - br, br, 0, 90) if br else [(x + w, y + h)]
    points += _arc(x + bl, y + h - bl, bl, 90, 180) if bl else [(x, y + h)]
    return points


def bubble_outline(
    x: float,
    y: float,
    w: float,
    h: float,
    radii: tuple[float, float, float, float],
    tail: str,
    body: float,
    right: bool,
) -> list[Point]:
    """A bubble's outline, its tail (`first`, `last` or empty) spliced in at the sender's side.

    Drawn for the left side and mirrored for mine, so both hooks are one shape.
    """
    if right:
        # Mirror: the sender's corners are the right ones.
        tl, tr, br, bl = radii
        radii = (tr, tl, bl, br)
    tl, tr, br, bl = radii
    reach, drop = TAIL_REACH * body, min(TAIL_DROP * body, h - 1.0)
    if tail == "first":
        tl = 0.0
    elif tail == "last":
        bl = 0.0
    points = rounded(x, y, w, h, (tl, tr, br, bl))
    if tail == "first":
        # The square top-left corner is points[0]; replace it with the hook.
        tip = (x - reach, y)
        hook = [(_r(x - reach + 0.15 * body), _r(y)), tip]
        hook += _quad(
            tip,
            (x - reach + 0.05 * body, y + 0.12 * body),
            (x - reach + 0.4 * body, y + 0.25 * body),
            3,
        )
        hook.append((x, _r(y + drop)))
        points = points[1:] + list(reversed(hook))
    elif tail == "last":
        corner = points.index((x, y + h))
        points = points[:corner] + _tail_last(x, y, h, reach, drop, body) + points[corner + 1 :]
    if right:
        cx = x + w / 2
        points = [(_r(2 * cx - px), py) for px, py in reversed(points)]
    return points


def _tail_last(x: float, y: float, h: float, reach: float, drop: float, body: float) -> list[Point]:
    """The bottom-left hook of a group's last bubble, running clockwise (bottom edge to side)."""
    bottom = y + h
    tip = (x - reach, bottom)
    out: list[Point] = [(_r(x + 0.2 * body), bottom), tip]
    out += _quad(tip, (x - 0.05 * body, bottom - 0.1 * body), (x, bottom - drop), 5)
    return out


def _check(x: float, y: float, s: float) -> list[Point]:
    """A tick as a thin filled shape: its short arm down to the foot, the long arm up."""
    a, b, c = (x, y - 0.45 * s), (x + 0.35 * s, y), (x + s, y - 0.85 * s)
    t = 0.09 * s
    return [
        (_r(a[0] - t), _r(a[1] + t)),
        (_r(b[0]), _r(b[1] + 1.6 * t)),
        (_r(c[0] + t), _r(c[1] + t)),
        (_r(c[0] - t), _r(c[1] - t)),
        (_r(b[0]), _r(b[1] - 1.6 * t)),
        (_r(a[0] + t), _r(a[1] - t)),
    ]


def _circle(cx: float, cy: float, r: float) -> list[Point]:
    return _arc(cx, cy, r, 0, 360, 24)[:-1]


def emoji_only(text: str) -> int:
    """How many emoji `text` is, when it is one to three emoji and nothing else; else 0."""
    count = 0
    for char in text.strip():
        if char.isspace():
            continue
        category = unicodedata.category(char)
        if category in ("Mn", "Cf", "Sk") or "︀" <= char <= "️":
            continue  # joiners, variation selectors, skin tones
        if category != "So" and not "\U0001f1e6" <= char <= "\U0001f1ff":
            return 0
        count += 1
    return count if 1 <= count <= 3 else 0


# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------


@dataclass
class _Group:
    sender: str
    rows: list[tuple[int, int, ChatRow]]
    """(position in `messages`, message number from 1, the row)."""


def _sequence(document: Document) -> list[_Group | tuple[int, ChatRow]]:
    """The rows as groups of one sender's messages, and the other rows between them."""
    out: list[_Group | tuple[int, ChatRow]] = []
    number = 0
    for position, row in enumerate(document.chat_rows):
        if row.kind == "message":
            number += 1
            last = out[-1] if out else None
            if last and isinstance(last, _Group) and last.sender == row.sender:
                last.rows.append((position, number, row))
                continue
            out.append(_Group(row.sender, [(position, number, row)]))
        else:
            out.append((position, row))
    return out


def _shown(setting: str, document: Document) -> bool:
    if setting == "always":
        return True
    if setting == "never":
        return False
    return len(document.chat_people) >= 3 or document.chat_style == "flat"


def _first_line(text: str) -> str:
    plain = text.replace("**", "").replace("`", "").replace("*", "")
    return plain.split("\n", 1)[0]


def _clipped(canvas: _Canvas, text: str, room: float, level: str) -> str:
    if canvas.measure(text, level) <= room:
        return text
    while text and canvas.measure(text + "…", level) > room:
        text = text[:-1]
    return text.rstrip() + "…"


@dataclass
class _Chat:
    document: Document
    canvas: _Canvas
    people: dict[str, tuple[int, ChatPerson]]
    left: float
    right: float
    names: bool
    avatars: bool
    messages: dict[int, ChatRow] = field(default_factory=dict)
    y: float = 0.0
    order: dict[str, int] = field(default_factory=dict)
    """Each person's colour index: the order of `people`, me left out."""

    @property
    def body(self) -> float:
        return self.canvas.body

    @property
    def c(self) -> ChatStyle:
        return self.canvas.theme.chat

    def colour(self, person: str) -> str:
        if self.canvas.look.mono:
            return ""
        return self.c.people[self.order[person] % len(self.c.people)]

    def mine(self, person: str) -> bool:
        return bool(self.document.chat_me) and person == self.document.chat_me

    # -- small rows -----------------------------------------------------------

    def pill(self, text: str, cx: float, top: float, level: str = "label") -> float:
        canvas = self.canvas
        h = canvas.size(level) * 1.9
        w = canvas.measure(text, level) + 1.6 * self.body
        points = rounded(cx - w / 2, top, w, h, (h / 2.6,) * 4)
        if canvas.look.mono:
            canvas.outline(points)
            paint, opacity = "", 1.0
        else:
            canvas.fill(points, self.c.paper)
            paint, opacity = self.c.grey, 1.0
        canvas.words(
            text,
            cx,
            top + h / 2 + canvas.size(level) * 0.35,
            level=level,
            anchor="middle",
            paint=paint,
            opacity=opacity,
        )
        return top + h

    def date(self, text: str) -> None:
        canvas = self.canvas
        if canvas.flat:
            mid = self.y + canvas.size("label") * 0.95
            canvas.hairline(self.left, self.right, mid, self.c.line)
        self.y = self.pill(text, (self.left + self.right) / 2, self.y)

    def note(self, text: str, position: int) -> None:
        canvas = self.canvas
        room = (self.right - self.left) * 0.85
        block = canvas.wrap(text, room, f"/messages/{position}/note", "label")
        paint, opacity = canvas.look.quiet(False)
        for index, line in enumerate(block.lines):
            canvas.words(
                line.text,
                (self.left + self.right) / 2,
                self.y + block.baseline(index),
                level="label",
                anchor="middle",
                paint=paint,
                opacity=opacity,
            )
        self.y += block.height

    def unread(self, count: int) -> None:
        canvas = self.canvas
        text = f"{count} unread message{'s' if count != 1 else ''}"
        h = canvas.size("label") * 2.0
        if canvas.look.mono:
            w = canvas.measure(text, "label") + self.body
            gap_left, gap_right = (self.left + self.right - w) / 2, (self.left + self.right + w) / 2
            canvas.hairline(self.left, gap_left, self.y + h / 2)
            canvas.hairline(gap_right, self.right, self.y + h / 2)
            paint = ""
        elif canvas.flat:
            canvas.hairline(self.left, self.right, self.y + h / 2, self.c.failed)
            w = canvas.measure(text, "label") + self.body
            paint = self.c.failed
        else:
            canvas.fill(
                _box(
                    self.left - SIDE * self.body,
                    self.y,
                    self.right - self.left + 2 * SIDE * self.body,
                    h,
                ),
                self.c.paper,
                0.75,
            )
            paint = canvas.look.strong
        if canvas.flat and not canvas.look.mono:
            canvas.words(
                text,
                self.right,
                self.y + h / 2 - 0.25 * self.body,
                level="label",
                anchor="end",
                paint=paint,
            )
        else:
            canvas.words(
                text,
                (self.left + self.right) / 2,
                self.y + h / 2 + canvas.size("label") * 0.35,
                level="label",
                anchor="middle",
                paint=paint,
            )
        self.y += h

    def typing(self, person: str) -> None:
        canvas = self.canvas
        if canvas.flat:
            name = self.people[person][1].name
            paint, opacity = canvas.look.quiet(False)
            canvas.words(
                f"{name} is typing…",
                self.left,
                canvas.baseline(self.y, "label"),
                level="label",
                paint=paint,
                opacity=opacity,
                italic=True,
            )
            self.y += canvas.size("label") * 1.4
            return
        mine = self.mine(person)
        h, w = 2.4 * self.body, 4.6 * self.body
        x = self.right - w if mine else self.text_left(person)
        points = rounded(x, self.y, w, h, (h / 2,) * 4)
        self.bubble_paint(points, mine)
        dot = 0.28 * self.body
        for i in (-1, 0, 1):
            cx = x + w / 2 + i * 1.05 * self.body
            if canvas.look.mono:
                canvas.fill(_circle(cx, self.y + h / 2, dot), "currentColor", 0.55)
            else:
                canvas.fill(
                    _circle(cx, self.y + h / 2, dot),
                    self.c.paper if mine and canvas.look.solid else self.c.grey,
                )
        self.y += h

    # -- bubbles --------------------------------------------------------------

    def text_left(self, person: str) -> float:
        offset = (AVATAR + AVATAR_GAP) * self.body if self.avatars and not self.mine(person) else 0
        return self.left + offset + self.reach

    @property
    def reach(self) -> float:
        """Room kept at each side for a tail, when there are tails."""
        return TAIL_REACH * self.body if self.document.chat_tails != "none" else 0.0

    def bubble_paint(self, points: list[Point], mine: bool) -> None:
        canvas = self.canvas
        if canvas.look.mono:
            canvas.outline(points, 0.1 if mine else 0.0)
        else:
            canvas.fill(points, canvas.look.mine if mine else self.c.paper)

    def avatar(self, person: str, cx: float, cy: float, d: float) -> None:
        canvas = self.canvas
        _, who = self.people[person]
        start = len(canvas.primitives)
        if canvas.look.mono:
            canvas.primitives.append(Ellipse(canvas.stroke, cx=cx, cy=cy, rx=d / 2, ry=d / 2))
            paint = ""
        else:
            canvas.fill(_circle(cx, cy, d / 2), self.colour(person))
            paint = self.c.paper
        canvas.primitives.append(
            TextRun(
                FURNITURE_ROLE,
                x=cx,
                y=cy + canvas.size("label") * 0.36,
                text=who.initials,
                level="label",
                anchor="middle",
                weight="bold",
                paint=paint,
            )
        )
        tag_since(canvas.primitives, start, Item.entry("person", person))

    def group(self, group: _Group) -> None:
        if self.canvas.flat:
            self.flat_group(group)
            return
        canvas = self.canvas
        mine = self.mine(group.sender)
        count = len(group.rows)
        last_bottom = self.y
        for index, (position, number, row) in enumerate(group.rows):
            first, last = index == 0, index == count - 1
            start = len(canvas.primitives)
            self.y = self.message(group.sender, position, number, row, first, last, mine)
            touches = (f"person:{group.sender}",) + ((f"message:{row.reply}",) if row.reply else ())
            tag_since(canvas.primitives, start, Item.entry("message", number, touches=touches))
            last_bottom = self.y
            if not last:
                self.y += GROUP_GAP * self.body
        if self.avatars and not mine:
            d = AVATAR * self.body
            self.avatar(group.sender, self.left + d / 2, self.bubble_bottom - d / 2, d)
        self.y = max(self.y, last_bottom)

    bubble_bottom: float = 0.0

    def message(
        self,
        sender: str,
        position: int,
        number: int,
        row: ChatRow,
        first: bool,
        last: bool,
        mine: bool,
    ) -> float:
        canvas, body, look = self.canvas, self.body, self.canvas.look
        pointer = f"/messages/{position}"
        column = self.right - self.text_left(sender)
        inner = BUBBLE_SHARE * (self.right - self.left) - 2 * PAD_X * body
        inner = min(inner, column - 2 * PAD_X * body)
        quiet, quiet_opacity = look.quiet(mine)
        label = canvas.size("label")

        # The meta run: edited, time, ticks.
        meta = " ".join(part for part in ("edited" if row.edited else "", row.time) if part)
        tick_w = 0.0
        if mine and row.status in ("sent", "delivered", "read"):
            tick_w = (1.0 if row.status == "sent" else 1.35) * label
        meta_w = (canvas.measure(meta, "label") if meta else 0.0) + (
            tick_w + (0.3 * label if meta and tick_w else 0.0)
        )

        # A lone emoji is drawn large only when it carries nothing a bubble would hold.
        plain = not (row.deleted or row.reply or row.forwarded or row.buttons)
        if plain and mine and row.status and (row.status == "failed" or not row.time):
            plain = False
        big = emoji_only(row.text) if plain else 0
        if big:
            size = BIG_EMOJI * body
            w = big * size * 1.3
            x = self.right - w if mine else self.text_left(sender)
            self.bubble_bottom = self.y + size * 1.15
            canvas.primitives.append(
                TextRun(
                    FURNITURE_ROLE, x=x, y=self.y + size * 0.95, text=row.text.strip(), size=size
                )
            )
            y = self.y + size * 1.2
            if meta:
                h = label * 1.6
                mw = meta_w + 0.8 * body
                mx = self.right - mw if mine else x
                points = rounded(mx, y, mw, h, (h / 2,) * 4)
                if look.mono:
                    canvas.outline(points)
                else:
                    canvas.fill(points, self.c.paper, 0.9)
                self.meta(
                    row, mx + 0.4 * body, y + h / 2 + label * 0.35, meta, tick_w, mine, solid=False
                )
                y += h
            self.bubble_bottom = y
            return self.reactions(row, x, w, y, mine)

        parts: list[tuple[str, float]] = []  # what stacks inside, and its height
        name = ""
        if self.names and not mine and first:
            person = self.people[sender][1]
            name = person.name + ("  · bot" if person.bot else "")
            parts.append(("name", label * 1.35))
        if row.forwarded:
            parts.append(("forwarded", label * 1.35))
        quote: tuple[str, str] | None = None
        if row.reply:
            quoted = self.messages[row.reply]
            quote = (quoted.sender, _first_line(quoted.text) if not quoted.deleted else "Deleted")
            parts.append(("quote", label * 3.1 + 0.3 * body))
        text = "This message was deleted" if row.deleted else row.text
        block = canvas.wrap(text, inner, f"{pointer}/text")
        last_line = block.lines[-1].width if block.lines else 0.0
        beside = bool(meta_w) and last_line + 0.6 * body + meta_w <= inner
        content_w = max(block.width, last_line + 0.6 * body + meta_w if beside else meta_w)
        if name:
            content_w = max(content_w, canvas.measure(name, "label", "bold"))
        if row.forwarded:
            content_w = max(content_w, canvas.measure("Forwarded", "label"))
        if quote:
            content_w = max(content_w, min(inner, canvas.measure(quote[1], "label") + 0.8 * body))
        text_h = block.height + (0.0 if beside or not meta_w else label * 1.3)
        h = sum(height for _, height in parts) + text_h + 2 * PAD_Y * body
        w = content_w + 2 * PAD_X * body
        x = self.right - self.reach - w if mine else self.text_left(sender)
        top = self.y

        # The outline: inner corners small, a tail where asked.
        small, big_r = INNER_RADIUS * body, RADIUS * body
        side_top = small if not first else big_r
        side_bottom = small if not last else big_r
        tail = ""
        tails = self.document.chat_tails
        if tails == "first" and first:
            tail = "first"
        elif tails == "last" and last:
            tail = "last"
        radii = (side_top, big_r, big_r, side_bottom)
        points = bubble_outline(x, top, w, h, radii, tail, body, mine)
        self.bubble_paint(points, mine)

        cx = x + PAD_X * body
        cy = top + PAD_Y * body
        for kind, height in parts:
            if kind == "name":
                canvas.words(
                    name,
                    cx,
                    cy + label * 0.95,
                    level="label",
                    weight="bold",
                    paint=self.colour(sender),
                )
            elif kind == "forwarded":
                canvas.words(
                    "Forwarded",
                    cx,
                    cy + label * 0.95,
                    level="label",
                    paint=quiet,
                    opacity=quiet_opacity,
                    italic=True,
                )
            elif kind == "quote" and quote:
                qw = content_w
                qh = height - 0.3 * body
                box = rounded(cx, cy, qw, qh, (0.3 * body,) * 4)
                if look.mono:
                    canvas.fill(box, "currentColor", 0.08)
                    canvas.fill(_box(cx, cy, 0.25 * body, qh), "currentColor")
                else:
                    canvas.fill(box, self.c.ink, 0.06 if not (mine and look.solid) else 0.18)
                    bar = look.strong if self.mine(quote[0]) else self.colour(quote[0])
                    canvas.fill(
                        _box(cx, cy, 0.25 * body, qh), self.c.paper if mine and look.solid else bar
                    )
                who = self.people[quote[0]][1].name if not self.mine(quote[0]) else "You"
                paint = (
                    ""
                    if look.mono
                    else (
                        self.c.paper
                        if mine and look.solid
                        else (look.strong if self.mine(quote[0]) else self.colour(quote[0]))
                    )
                )
                canvas.words(
                    who,
                    cx + 0.6 * body,
                    cy + label * 1.2,
                    level="label",
                    weight="bold",
                    paint=paint,
                )
                canvas.words(
                    _clipped(canvas, quote[1], qw - 0.9 * body, "label"),
                    cx + 0.6 * body,
                    cy + label * 2.55,
                    level="label",
                    paint=look.text(mine),
                )
            cy += height
        if row.deleted:
            canvas.block(block, cx, cy, paint=quiet, opacity=quiet_opacity, italic=True)
        else:
            canvas.block(block, cx, cy, paint=look.text(mine))
        if meta_w:
            if beside:
                baseline = cy + block.baseline(len(block.lines) - 1)
            else:
                baseline = cy + block.height + label * 1.05
            self.meta(
                row, x + w - PAD_X * body - meta_w, baseline, meta, tick_w, mine, solid=look.solid
            )
        if mine and row.status == "failed":
            r = 0.8 * body
            fx, fy = x - r - 0.4 * body, top + h / 2
            if look.mono:
                canvas.primitives.append(Ellipse(canvas.stroke, cx=fx, cy=fy, rx=r, ry=r))
                paint = ""
            else:
                canvas.fill(_circle(fx, fy, r), self.c.failed)
                paint = self.c.paper
            canvas.primitives.append(
                TextRun(
                    FURNITURE_ROLE,
                    x=fx,
                    y=fy + label * 0.36,
                    text="!",
                    level="label",
                    anchor="middle",
                    weight="bold",
                    paint=paint,
                )
            )
        self.bubble_bottom = top + h
        y = self.reactions(row, x, w, top + h, mine)
        return self.buttons(row, x, y, position)

    def meta(
        self,
        row: ChatRow,
        x: float,
        baseline: float,
        meta: str,
        tick_w: float,
        mine: bool,
        solid: bool,
    ) -> None:
        canvas, look = self.canvas, self.canvas.look
        quiet, opacity = look.quiet(mine and solid)
        label = canvas.size("label")
        if meta:
            canvas.words(meta, x, baseline, level="label", paint=quiet, opacity=opacity)
            x += canvas.measure(meta, "label") + 0.3 * label
        if not tick_w:
            return
        s = 0.8 * label
        if look.mono:
            colour, alpha = "currentColor", 1.0 if row.status == "read" else 0.55
        elif mine and solid:
            colour, alpha = self.c.paper, 1.0 if row.status == "read" else 0.7
        else:
            colour, alpha = (look.tick, 1.0) if row.status == "read" else (self.c.grey, 1.0)
        canvas.fill(_check(x, baseline - 0.1 * label, s), colour, alpha)
        if row.status in ("delivered", "read"):
            canvas.fill(_check(x + 0.4 * label, baseline - 0.1 * label, s), colour, alpha)

    def reactions(self, row: ChatRow, x: float, w: float, bottom: float, mine: bool) -> float:
        if not row.reactions:
            return bottom
        canvas, body = self.canvas, self.body
        label = canvas.size("label")
        h = label * 1.8
        top = bottom - h / 2 + 0.1 * body
        px = x + 0.6 * body
        widths = [canvas.measure(text, "label") + 0.9 * body for text in row.reactions]
        total = sum(widths) + 0.3 * body * (len(widths) - 1)
        px = max(min(px, self.right - total), self.left)
        for text, pw in zip(row.reactions, widths, strict=True):
            points = rounded(px, top, pw, h, (h / 2,) * 4)
            if canvas.look.mono:
                canvas.outline(points)
            else:
                canvas.fill(
                    rounded(px - 1.5, top - 1.5, pw + 3, h + 3, (h / 2 + 1.5,) * 4), self.background
                )
                canvas.fill(points, self.c.paper)
            canvas.words(
                text,
                px + pw / 2,
                top + h / 2 + label * 0.35,
                level="label",
                anchor="middle",
                paint=canvas.look.text(False),
            )
            px += pw + 0.3 * body
        return top + h

    @property
    def background(self) -> str:
        return self.canvas.look.background or self.c.paper

    def buttons(self, row: ChatRow, x: float, y: float, position: int) -> float:
        if not row.buttons:
            return y
        canvas, body, look = self.canvas, self.body, self.canvas.look
        h = 2.4 * body
        for index, text in enumerate(row.buttons):
            y += 0.35 * body
            w = canvas.measure(text, "body") + 2.0 * body
            if w > self.right - x:
                raise FitError(
                    f"quick reply {index + 1} is wider than the chat: shorten it.",
                    pointer=f"/messages/{position}/buttons/{index}",
                )
            points = rounded(x, y, w, h, (h / 2,) * 4)
            if look.mono:
                canvas.outline(points)
                paint = ""
            else:
                canvas.fill(points, look.strong)
                canvas.fill(
                    rounded(x + 1.3, y + 1.3, w - 2.6, h - 2.6, (h / 2 - 1.3,) * 4), self.c.paper
                )
                paint = look.strong
            canvas.words(
                text,
                x + w / 2,
                y + h / 2 + canvas.size("body") * 0.35,
                anchor="middle",
                paint=paint,
            )
            y += h
        return y

    # -- flat -----------------------------------------------------------------

    def flat_group(self, group: _Group) -> None:
        canvas, body, look = self.canvas, self.body, self.canvas.look
        d = AVATAR * body
        if self.avatars:
            self.avatar(group.sender, self.left + d / 2, self.y + d / 2, d)
        x = self.left + (d + 0.8 * body if self.avatars else 0.0)
        room = self.right - x
        label = canvas.size("label")
        person = self.people[group.sender][1]
        name = person.name + ("  · bot" if person.bot else "")
        top = self.y
        base = canvas.baseline(self.y, "body")
        canvas.words(name, x, base, weight="bold")
        time = group.rows[0][2].time
        if time:
            paint, opacity = look.quiet(False)
            canvas.words(
                time,
                x + canvas.measure(name, "body", "bold") + 0.6 * body,
                base,
                level="label",
                paint=paint,
                opacity=opacity,
            )
        self.y += canvas.size("body") * 1.45
        for position, number, row in group.rows:
            start = len(canvas.primitives)
            pointer = f"/messages/{position}"
            if row.forwarded:
                paint, opacity = look.quiet(False)
                canvas.words(
                    "Forwarded",
                    x,
                    canvas.baseline(self.y, "label"),
                    level="label",
                    paint=paint,
                    opacity=opacity,
                    italic=True,
                )
                self.y += label * 1.4
            if row.reply:
                quoted = self.messages[row.reply]
                qh = label * 2.9
                canvas.fill(
                    _box(x, self.y, 0.25 * body, qh),
                    "currentColor" if look.mono else self.colour(quoted.sender),
                    1.0 if not look.mono else 0.6,
                )
                who = self.people[quoted.sender][1].name
                canvas.words(
                    who, x + 0.7 * body, self.y + label * 1.1, level="label", weight="bold"
                )
                canvas.words(
                    _clipped(
                        canvas,
                        _first_line(quoted.text) if not quoted.deleted else "Deleted",
                        room - body,
                        "label",
                    ),
                    x + 0.7 * body,
                    self.y + label * 2.45,
                    level="label",
                )
                self.y += qh + 0.3 * body
            if row.deleted:
                block = canvas.wrap("This message was deleted", room, f"{pointer}/text")
                paint, opacity = look.quiet(False)
                canvas.block(block, x, self.y, paint=paint, opacity=opacity, italic=True)
            else:
                block = canvas.wrap(row.text, room, f"{pointer}/text")
                canvas.block(block, x, self.y)
            self.y += block.height
            if row.edited:
                paint, opacity = look.quiet(False)
                canvas.words(
                    "(edited)",
                    x + block.lines[-1].width + 0.4 * body,
                    self.y - block.height + block.baseline(len(block.lines) - 1),
                    level="label",
                    paint=paint,
                    opacity=opacity,
                )
            if row.reactions:
                self.y += 0.3 * body
                h = label * 1.8
                px = x
                for text in row.reactions:
                    pw = canvas.measure(text, "label") + 0.9 * body
                    points = rounded(px, self.y, pw, h, (h / 2,) * 4)
                    if look.mono:
                        canvas.outline(points)
                    else:
                        canvas.fill(points, self.c.line)
                    canvas.words(
                        text,
                        px + pw / 2,
                        self.y + h / 2 + label * 0.35,
                        level="label",
                        anchor="middle",
                        paint="" if look.mono else self.c.ink,
                    )
                    px += pw + 0.3 * body
                self.y += h
            self.y = self.buttons(row, x, self.y, position)
            touches = (f"person:{group.sender}",) + ((f"message:{row.reply}",) if row.reply else ())
            tag_since(canvas.primitives, start, Item.entry("message", number, touches=touches))
            self.y += 0.25 * body
        self.y = max(self.y, top + d)


# --------------------------------------------------------------------------
# The drawing
# --------------------------------------------------------------------------


def chat_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Lay a chat out top to bottom: frame, header, rows, composer."""
    body = float(theme.scale["body"])
    mono = document.chat_colors == "mono"
    if mono:
        look = _Look(mono=True)
    else:
        background, tint, strong, tick = theme.chat.schemes[document.chat_scheme]
        solid = document.chat_fill == "solid"
        look = _Look(
            mono=False,
            style=theme.chat,
            background=background,
            mine=strong if solid else tint,
            strong=strong,
            tick=tick,
            solid=solid,
        )
    flat = document.chat_style == "flat"
    width = SCREEN[document.chat_screen] * body
    canvas = _Canvas(theme, measurer, look, flat, body, width)
    framed = not flat and document.chat_frame == "phone"
    composer = bool(document.chat_composer or document.chat_draft)
    radius = (COMPOSER / 2 + INSET) * body
    side = SIDE * body
    people = {person.id: (index, person) for index, person in enumerate(document.chat_people)}
    chat = _Chat(
        document=document,
        canvas=canvas,
        people=people,
        left=side,
        right=width - side,
        names=_shown(document.chat_names, document),
        avatars=_shown(document.chat_avatars, document),
    )
    # Colours go to the others first, in `people` order, and mine comes last.
    ordered = sorted(document.chat_people, key=lambda person: person.id == document.chat_me)
    chat.order = {person.id: index for index, person in enumerate(ordered)}
    number = 0
    for row in document.chat_rows:
        if row.kind == "message":
            number += 1
            chat.messages[number] = row

    # The header, drawn after the background is known; its height is fixed.
    header_h = (HEADER * body) if document.chat_header else 0.0
    if flat and document.chat_header:
        header_h = (4.4 if document.chat_header[1] else 3.2) * body
    chat.y = header_h + (ROW_GAP * body if header_h or framed else 0.0)
    if not framed and not header_h:
        chat.y = 0.0
    background_at = len(canvas.primitives)

    for index, entry in enumerate(_sequence(document)):
        if index:
            chat.y += ROW_GAP * body
        if isinstance(entry, _Group):
            chat.group(entry)
        else:
            position, row = entry
            if row.kind == "date":
                chat.date(row.text)
            elif row.kind == "note":
                chat.note(row.text, position)
            elif row.kind == "unread":
                chat.unread(row.unread)
            else:
                chat.typing(row.sender)
    bottom = chat.y + (ROW_GAP * body if framed or composer else 0.0)

    if composer:
        h = COMPOSER * body
        inset = INSET * body if framed else 0.0
        send = bool(document.chat_draft)
        x0, x1 = inset if framed else 0.0, width - (inset if framed else 0.0)
        if send:
            x1 -= h + 0.5 * body
        r = h / 2 if not flat else 0.6 * body
        points = rounded(x0, bottom, x1 - x0, h, (r,) * 4)
        if mono:
            canvas.outline(points)
        else:
            canvas.fill(points, theme.chat.line)
            canvas.fill(
                rounded(x0 + 1, bottom + 1, x1 - x0 - 2, h - 2, (r - 1,) * 4), theme.chat.paper
            )
        base = bottom + h / 2 + canvas.size("body") * 0.35
        if send:
            draft = document.chat_draft
            canvas.words(draft, x0 + 1.1 * body, base, paint="" if mono else theme.chat.ink)
            caret_x = x0 + 1.1 * body + canvas.measure(draft) + 1.5
            canvas.fill(
                _box(caret_x, base - 0.95 * body, 1.4, 1.2 * body),
                "currentColor" if mono else look.strong,
            )
            cx, cy = width - (inset if framed else 0.0) - h / 2, bottom + h / 2
            if mono:
                canvas.outline(_circle(cx, cy, h / 2))
            else:
                canvas.fill(_circle(cx, cy, h / 2), look.strong)
            a = 0.36 * h
            canvas.primitives.append(
                Polygon(
                    FURNITURE_ROLE,
                    points=(
                        (cx - a * 0.55, cy - a * 0.75),
                        (cx + a * 0.8, cy),
                        (cx - a * 0.55, cy + a * 0.75),
                        (cx - a * 0.25, cy),
                    ),
                    fill="solid",
                    fill_colour="currentColor" if mono else theme.chat.paper,
                    region=True,
                )
            )
            if canvas.measure(draft) + 2.5 * body > x1 - x0:
                raise FitError(
                    "the draft is wider than the input bar: shorten it.", pointer="/draft"
                )
        else:
            if canvas.measure(document.chat_composer) + 2.2 * body > x1 - x0:
                raise FitError(
                    "the composer label is wider than the input bar: shorten it.",
                    pointer="/composer",
                )
            paint, opacity = look.quiet(False)
            canvas.words(
                document.chat_composer, x0 + 1.1 * body, base, paint=paint, opacity=opacity
            )
        bottom += h + (inset if framed else 0.0)
    elif framed:
        bottom += 0.0
    height = bottom

    # Backgrounds and the header, under everything drawn so far.
    under: list[Primitive] = []
    if framed:
        shape = rounded(0.0, 0.0, width, height, (radius,) * 4)
        if not mono:
            under.append(
                Polygon(
                    FURNITURE_ROLE,
                    points=tuple(shape),
                    fill="solid",
                    fill_colour=look.background,
                    region=True,
                )
            )
    if document.chat_header:
        name, subtitle = document.chat_header
        sub = _Canvas(theme, measurer, look, flat, body, width)
        if flat:
            sub.words(
                name, side, sub.baseline(0.6 * body, "heading"), level="heading", weight="bold"
            )
            if subtitle:
                paint, opacity = look.quiet(False)
                sub.words(
                    subtitle,
                    side,
                    sub.baseline(2.6 * body, "label"),
                    level="label",
                    paint=paint,
                    opacity=opacity,
                )
            sub.hairline(0.0, width, header_h)
        else:
            top_shape = rounded(
                0.0, 0.0, width, header_h, (radius, radius, 0.0, 0.0) if framed else (0.0,) * 4
            )
            if not mono:
                sub.fill(top_shape, theme.chat.paper)
            sub.hairline(0.0, width, header_h)
            d = 2.8 * body
            cx, cy = side + d / 2 + 0.3 * body, header_h / 2 + 0.25 * body
            others = [p for p in document.chat_people if p.id != document.chat_me]
            initials = "".join(word[:1] for word in name.split() if word[:1].isalpha())[:2].upper()
            colour = theme.chat.people[0] if len(others) == 1 else look.strong
            if mono:
                sub.primitives.append(Ellipse(sub.stroke, cx=cx, cy=cy, rx=d / 2, ry=d / 2))
            else:
                sub.fill(_circle(cx, cy, d / 2), colour)
            if initials:
                sub.primitives.append(
                    TextRun(
                        FURNITURE_ROLE,
                        x=cx,
                        y=cy + sub.size("label") * 0.36,
                        text=initials,
                        level="label",
                        anchor="middle",
                        weight="bold",
                        paint="" if mono else theme.chat.paper,
                    )
                )
            tx = cx + d / 2 + 0.7 * body
            sub.words(
                name,
                tx,
                cy - 0.15 * body if subtitle else cy + 0.35 * body,
                weight="bold",
                paint="" if mono else theme.chat.ink,
            )
            if subtitle:
                paint, opacity = look.quiet(False)
                sub.words(
                    subtitle, tx, cy + 1.05 * body, level="label", paint=paint, opacity=opacity
                )
            if (
                tx + max(sub.measure(name, "body", "bold"), sub.measure(subtitle, "label"))
                > width - side
            ):
                raise FitError(
                    "the header is wider than the chat: shorten its name or subtitle.",
                    pointer="/header",
                )
        under.extend(sub.primitives)
    canvas.primitives[background_at:background_at] = under
    if framed:
        canvas.primitives.append(
            Path(
                canvas.stroke,
                points=tuple(rounded(0.0, 0.0, width, height, (radius,) * 4)),
                closed=True,
            )
        )
    return Scene(
        width=width,
        height=max(height, 1.0),
        primitives=tuple(canvas.primitives),
        title=document.title,
        description=document.description,
    )


# --------------------------------------------------------------------------
# The transcript
# --------------------------------------------------------------------------


def _ascii_emoji(text: str) -> str:
    """Emoji spelled as `:name:`, for an ASCII transcript; joiners and modifiers dropped."""
    out = []
    for char in text:
        category = unicodedata.category(char)
        if ord(char) < 128 or category not in ("So", "Mn", "Cf", "Sk"):
            out.append(char)
        elif category == "So" and not "\U0001f3fb" <= char <= "\U0001f3ff":
            out.append(":" + unicodedata.name(char, "emoji").lower().replace(" ", "-") + ":")
    return "".join(out)


def chat_text(document: Document, width: int, charset: str) -> str:
    """The chat as a transcript: `[10:03] Me: Return an item ✓✓`, one entry per row.

    Dates are `--- Yesterday ---`, notes `* Ana joined`, an unread band
    `--- 2 unread messages ---`; a reply is `> Ana: first line…` above its message,
    buttons `[Track an order]` under it, reactions in parentheses after it. In ASCII
    an emoji is spelled by its name, `:party-popper:`.

    Raises:
        FitError: a word is wider than the width.
    """
    names = {person.id: person.name for person in document.chat_people}
    ascii_only = charset == "ascii"
    ticks = {"sent": "✓", "delivered": "✓✓", "read": "✓✓ read", "failed": "! failed"}
    if ascii_only:
        ticks = {"sent": "v", "delivered": "vv", "read": "vv read", "failed": "! failed"}

    def said(text: str, pointer: str) -> str:
        return " ".join(label_lines(_ascii_emoji(text) if ascii_only else text, charset, pointer))

    # (head, text, pointer, lines before, lines after): a head of "" is a plain line.
    entries: list[tuple[str, str, str, list[str], list[tuple[str, str]]]] = []
    messages: dict[int, ChatRow] = {}
    number = 0
    for position, row in enumerate(document.chat_rows):
        pointer = f"/messages/{position}"
        if row.kind == "date":
            entries.append(("", f"--- {said(row.text, pointer + '/date')} ---", pointer, [], []))
        elif row.kind == "note":
            entries.append(("*", said(row.text, pointer + "/note"), pointer, [], []))
        elif row.kind == "unread":
            plural = "s" if row.unread != 1 else ""
            entries.append(("", f"--- {row.unread} unread message{plural} ---", pointer, [], []))
        elif row.kind == "typing":
            entries.append(
                ("", said(f"{names[row.sender]} is typing...", pointer), pointer, [], [])
            )
        else:
            number += 1
            messages[number] = row
            before: list[str] = []
            if row.reply:
                quoted = messages[row.reply]
                quote = "Deleted" if quoted.deleted else quoted.text.split("\n", 1)[0]
                before.append(said(f"> {names[quoted.sender]}: {quote}", pointer))
            head = said((f"[{row.time}] " if row.time else "") + f"{names[row.sender]}:", pointer)
            text = "(deleted)" if row.deleted else said(row.text, f"{pointer}/text")
            if row.forwarded:
                text = "(forwarded) " + text
            extras = []
            if row.edited:
                extras.append("(edited)")
            if row.status:
                extras.append(ticks[row.status])
            if row.reactions:
                extras.append("(" + ", ".join(said(r, pointer) for r in row.reactions) + ")")
            after = [
                (said(f"[{button}]", f"{pointer}/buttons/{index}"), f"{pointer}/buttons/{index}")
                for index, button in enumerate(row.buttons)
            ]
            entries.append((head, " ".join([text, *extras]), f"{pointer}/text", before, after))
    # Each entry's longest word beside its own head (quotes stand on their own line);
    # the widest of those names the width. A head is checked even with no word after it.
    needs = [
        (cells(word) + (cells(head) + 1 if head else 0), word, pointer)
        for head, text, pointer, before, after in entries
        for word in [*text.split(), *(w for line, _ in after for w in line.split())]
    ]
    needs += [
        (cells(word), word, pointer)
        for _, _, pointer, before, _ in entries
        for word in (w for line in before for w in line.split())
    ]
    needs += [(cells(head), head, pointer) for head, _, pointer, _, _ in entries if head]
    if needs:
        need, word, pointer = max(needs, key=lambda entry: entry[0])
        if need > width:
            raise too_wide(pointer, f"the word {word!r}", need, width)
    lines: list[str] = []
    for head, text, pointer, before, after in entries:
        for line in before:
            lines.extend(wrapped(line, width, pointer, width))
        if not head:
            lines.extend(wrapped(text, width, pointer, width))
            continue
        indent = cells(head) + 1
        body = wrapped(text, max(width - indent, 1), pointer, width, extra=indent)
        lines.append(f"{head} {body[0]}")
        lines.extend(" " * indent + more for more in body[1:])
        for button, where in after:
            more = wrapped(button, max(width - indent, 1), where, width, extra=indent)
            lines.extend(" " * indent + part for part in more)
    lines.extend(caption_lines(document.caption, width, charset))
    return finished(lines)


__all__ = ["bubble_outline", "chat_scene", "chat_text", "emoji_only", "rounded"]
