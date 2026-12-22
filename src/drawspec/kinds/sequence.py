"""The `sequence` kind: who says what to whom, in order.

A layout family of its own, and the simplest one: nothing is ranked or routed.
Participants are columns in the order written, messages are rows in the order
written, and every decision left is a width or a height.

**Columns** are as far apart as their messages need. Every gap starts wide
enough for the two heads either side of it and for whatever hangs off the
lifeline on its left — activation bars, a message to itself and its label —
and then each message, shortest span first, widens the gaps it crosses evenly
until its label fits over its arrow. A diagram that ends up wider than the
canvas is tried again with heads and labels wrapped narrower, and only then
refused, naming the longest label.

**Rows** are as tall as their labels. A message is its label with the arrow
under it; a message to itself is a hook beside its label; a fragment adds a row
for its tab above its first message and a frame's padding below its last, and
each `else` a row for its divider and condition.

**Activation bars are inferred.** A call (`flow` or `strong`) from A to B is
answered by the first later `weak` reply from B to A, and B carries a bar from
the call's row to the reply's. Calls inside calls nest their bars, each set half
a bar to the right of the one it is inside. An unanswered call gets no bar,
which is the honest drawing of an asynchronous one.

**Nothing crosses a word.** A label over a long message sits across the
lifelines between its ends, and the frame of a group of lifelines may run
through a label that crosses it; both are `Path`s, and `drawspec.clearance`
breaks them under the words like every other stroke.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from drawspec.errors import FitError
from drawspec.geometry import Box, size_box
from drawspec.kinds.common import box_primitives
from drawspec.routing import Route, edge_primitives
from drawspec.scene import (
    Ellipse,
    Item,
    Path,
    Polygon,
    Primitive,
    Scene,
    TextLine,
    TextSpan,
    moved,
    tagged,
)
from drawspec.schema import Document, Fragment, Message
from drawspec.text.measure import TextMeasurer
from drawspec.text.wrap import TextBlock, wrap
from drawspec.textgrid import (
    Grid,
    box_glyphs,
    boxed,
    caption_lines,
    cells,
    centred,
    finished,
    head,
    label_lines,
    line_style,
    plain,
    spelt,
    too_wide,
)
from drawspec.theme import Theme

#: The role a fragment's frame and its tab are drawn in: a thin solid line, so
#: it reads as a frame round messages and not as one of them.
FRAME: Final = "link"

#: The role an `else` divider is drawn in — dashed, as UML draws one.
DIVIDER: Final = "aside"

#: The role an activation bar is outlined in: the weight of a call's arrow.
BAR: Final = "flow"

#: The role a group of lifelines is framed in, as a `flow` frames its groups.
GROUP: Final = "group"

#: The role the stick figure's head is outlined in: the default box's line, as a
#: state machine's dot borrows it.
FIGURE_HEAD_ROLE: Final = "step"

#: The role a message's note is set in.
NOTE: Final = "note"

#: The participant role drawn as a person: the UML stick figure, its name under it.
ACTOR: Final = "actor"

#: The stick figure's parts, in units, and the role its strokes are drawn in —
#: the weight of a call's arrow, as an activation bar is.
FIGURE: Final = "flow"
FIGURE_HEAD: Final = 6.0
FIGURE_BODY: Final = 13.0
FIGURE_LEGS: Final = 12.0
FIGURE_WIDTH: Final = 20.0
FIGURE_HEIGHT: Final = FIGURE_HEAD * 2 + FIGURE_BODY + FIGURE_LEGS
FIGURE_GAP: Final = 4.0

#: The message roles that open an activation bar on their receiver.
CALLS: Final = ("flow", "strong")

#: The message role that closes one.
REPLY: Final = "weak"

#: What share of the canvas a head, a label and a note may be wrapped to — widest
#: first. A diagram that does not fit is tried again a step narrower before it is
#: refused, so a long label wraps to two lines rather than widening every gap.
WIDTHS: Final = ((0.22, 0.34, 0.26), (0.18, 0.27, 0.2), (0.15, 0.21, 0.16))

#: Lengths in units, a unit being the body size over eleven, so the spacing
#: shrinks with the type when the fit pass shrinks it.
HEAD_GAP: Final = 16.0
LABEL_MARGIN: Final = 6.0
LABEL_GAP: Final = 3.0
ROW_GAP: Final = 10.0
HOOK: Final = 18.0
HOOK_DROP: Final = 14.0
FRAME_PAD: Final = 8.0
GROUP_PAD: Final = 8.0
TAB_PAD: Final = 4.0
TAB_CUT: Final = 5.0
BAR_OVERHANG: Final = 3.0


@dataclass(frozen=True)
class Activation:
    """One activation bar: a participant busy from a call's row to its reply's."""

    participant: int
    start: int
    """The index of the call that opened it."""

    end: int
    """The index of the reply that closed it."""

    depth: int
    """How many bars on the same lifeline it is inside."""


@dataclass(frozen=True)
class SequenceDrawing:
    """The finished geometry, in final coordinates, for tests and the scene."""

    scene: Scene
    lifelines: dict[str, float] = field(default_factory=dict)
    """Each participant's lifeline x."""

    arrows: tuple[tuple[tuple[float, float], ...], ...] = ()
    """Each message's route, in message order: tail first, head last."""

    bars: tuple[tuple[Activation, tuple[float, float, float, float]], ...] = ()
    """Each activation and its rectangle — left, top, right, bottom."""

    frames: tuple[tuple[float, float, float, float], ...] = ()
    """Each fragment's frame, in document order — left, top, right, bottom."""

    groups: tuple[tuple[float, float, float, float], ...] = ()
    """Each group's frame, in document order."""

    labels: tuple[tuple[float, float, float, float] | None, ...] = ()
    """Each message's label box, or `None` for a bare arrow."""

    notes: float | None = None
    """The x the note column starts at, when there are notes."""


def activations(document: Document) -> tuple[Activation, ...]:
    """Every activation bar the messages imply, ordered by lifeline and start.

    A reply closes the most recent call still open between the same two
    participants the other way, so a call made inside a call is answered first.
    A reply inside one branch of an `alt` does not end a call made before the
    frame: the other branches answer it too, so the bar runs to the last answer
    in the frame.
    """
    index = {participant.id: position for position, participant in enumerate(document.participants)}
    rows = {message.id: row for row, message in enumerate(document.messages) if message.id}
    alternatives: list[tuple[int, int, tuple[int, ...]]] = [
        (rows[fragment.start], rows[fragment.end], tuple(rows[b.at] for b in fragment.branches))
        for fragment in document.fragments
        if fragment.operator == "alt"
    ]
    open_calls: list[tuple[int, int, int]] = []
    closed: list[tuple[int, int, int]] = []
    answered: set[int] = set()
    for row, message in enumerate(document.messages):
        sender, receiver = index[message.source], index[message.target]
        if sender == receiver or row in answered:
            continue
        if message.role in CALLS:
            open_calls.append((sender, receiver, row))
        elif message.role == REPLY:
            for position in range(len(open_calls) - 1, -1, -1):
                caller, callee, start = open_calls[position]
                if caller == receiver and callee == sender:
                    del open_calls[position]
                    end = row
                    for first, last, dividers in alternatives:
                        if not first <= row <= last or first <= start <= last:
                            continue
                        branch = sum(1 for at in dividers if at <= row)
                        for later in range(row + 1, last + 1):
                            other = document.messages[later]
                            if (
                                other.role == REPLY
                                and (index[other.source], index[other.target]) == (sender, receiver)
                                and sum(1 for at in dividers if at <= later) > branch
                            ):
                                answered.add(later)
                                end = max(end, later)
                    closed.append((sender, start, end))
                    break
    closed.sort()
    found: list[Activation] = []
    for participant, start, end in closed:
        depth = sum(
            1 for bar in found if bar.participant == participant and bar.start <= start <= bar.end
        )
        found.append(Activation(participant, start, end, depth))
    return tuple(found)


def sequence_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as a sequence diagram."""
    return sequence_drawing(document, theme, measurer).scene


def sequence_drawing(document: Document, theme: Theme, measurer: TextMeasurer) -> SequenceDrawing:
    """Lay `document` out at the widest wrap that fits the canvas.

    Raises:
        FitError: not even the narrowest wrap fits, naming the longest label.
    """
    attempt: SequenceDrawing | None = None
    for heads, labels, notes in WIDTHS:
        attempt = _Layout(document, theme, measurer, heads, labels, notes).drawing()
        if theme.canvas.width_mode != "fixed" or attempt.scene.width <= theme.canvas.width + 0.01:
            return attempt
    assert attempt is not None  # noqa: S101 - type narrowing only
    texts = [message.text for message in document.messages if message.text]
    longest = max(texts, key=len, default="")
    raise FitError(
        f"this sequence needs {attempt.scene.width:.0f} units across and the canvas is "
        f"{theme.canvas.width:.0f}: {len(document.participants)} lifelines"
        + (f", the longest label {longest[:40]!r}" if longest else "")
        + ". Shorten the longest labels and names, split the diagram into phases, or "
        "give it more width."
    )


class _Layout:
    """One attempt at the layout, at one pair of wrap widths."""

    def __init__(
        self,
        document: Document,
        theme: Theme,
        measurer: TextMeasurer,
        head_share: float,
        label_share: float,
        note_share: float,
    ) -> None:
        self.document = document
        self.theme = theme
        self.measurer = measurer
        self.unit = theme.scale["body"] / 11
        self.bar = theme.sequence.activation
        canvas = theme.canvas.width
        self.index = {
            participant.id: position for position, participant in enumerate(document.participants)
        }
        self.message_index = {
            message.id: row for row, message in enumerate(document.messages) if message.id
        }
        self.bars = activations(document)

        self.actors = {
            position
            for position, participant in enumerate(document.participants)
            if participant.role == ACTOR
        }
        # An actor's name is words with no box under the figure, as a `note` head is.
        boxes = [
            size_box(
                participant.text,
                theme=theme,
                measurer=measurer,
                role=NOTE if position in self.actors else participant.role,
                level="body",
                max_width=canvas * head_share,
            )
            for position, participant in enumerate(document.participants)
        ]
        self.figure = (FIGURE_HEIGHT + FIGURE_GAP) * self.unit if self.actors else 0.0
        boxed = [box.height for position, box in enumerate(boxes) if position not in self.actors]
        tallest = max(boxed or [box.height for box in boxes])
        self.boxes = [
            box.resized(width=max(box.width, FIGURE_WIDTH * self.unit))
            if position in self.actors
            else box.resized(height=tallest)
            for position, box in enumerate(boxes)
        ]
        # Every head stands on one line, where the lifelines start: an actor's
        # figure rises above its name, past the top of the boxes beside it.
        self.heads_height = max(
            [tallest, *(self.boxes[position].height + self.figure for position in self.actors)]
        )
        self.label_width = canvas * label_share
        self.blocks = [self._wrap(message.text, self.label_width) for message in document.messages]
        self.note_blocks = [
            self._wrap(message.note, canvas * note_share) for message in document.messages
        ]
        self.guards = [
            self._wrap(f"[{fragment.text}]" if fragment.text else "", self.label_width)
            for fragment in document.fragments
        ]
        self.branch_blocks = [
            [
                self._wrap(f"[{branch.text}]" if branch.text else "", self.label_width)
                for branch in fragment.branches
            ]
            for fragment in document.fragments
        ]
        self.group_of: dict[int, int] = {
            self.index[member]: position
            for position, group in enumerate(document.groups)
            for member in group.members
        }

    # -- small helpers ------------------------------------------------------

    def _wrap(self, text: str, width: float) -> TextBlock | None:
        if not text:
            return None
        return wrap(text, width, self.measurer, theme=self.theme, level="label")

    def _rows(self, message: Message) -> tuple[int, int]:
        return self.index[message.source], self.index[message.target]

    def _offsets(self, participant: int, row: int) -> tuple[float, float]:
        """How far left and right of its lifeline a participant's bars reach at `row`."""
        active = [
            bar
            for bar in self.bars
            if bar.participant == participant and bar.start <= row <= bar.end
        ]
        if not active:
            return 0.0, 0.0
        half = self.bar / 2
        return (
            min(bar.depth * half - half for bar in active),
            max(bar.depth * half + half for bar in active),
        )

    def _reach(self, participant: int) -> tuple[float, float]:
        """How far left and right of its lifeline anything below the head reaches."""
        left = right = 0.0
        for row, message in enumerate(self.document.messages):
            sender, receiver = self._rows(message)
            if participant not in (sender, receiver):
                continue
            low, high = self._offsets(participant, row)
            left, right = min(left, low), max(right, high)
            if sender == receiver:
                right = max(right, high + self._hook_reach(row))
        return -left, right

    def _hook_reach(self, row: int) -> float:
        """How far right of its start a message to itself reaches, label included."""
        block = self.blocks[row]
        reach = HOOK * self.unit
        return reach + (LABEL_GAP * self.unit + block.width if block else 0.0)

    def _range(self, fragment: Fragment) -> tuple[int, int]:
        return self.message_index[fragment.start], self.message_index[fragment.end]

    # -- the layout ---------------------------------------------------------

    def _columns(self) -> list[float]:
        """Each lifeline's x, from the left one at zero."""
        unit = self.unit
        count = len(self.boxes)
        reach = [self._reach(position) for position in range(count)]
        gaps: list[float] = []
        for left in range(count - 1):
            right = left + 1
            heads = self.boxes[left].width / 2 + self.boxes[right].width / 2 + HEAD_GAP * unit
            below = reach[left][1] + reach[right][0] + 2 * LABEL_MARGIN * unit
            gap = max(heads, below)
            first, second = self.group_of.get(left), self.group_of.get(right)
            if first != second:
                gap += GROUP_PAD * unit * ((first is not None) + (second is not None))
            gaps.append(gap)

        shaft = self.theme.edge.min_shaft_length + self.theme.widest_head
        spans: list[tuple[int, int, int]] = []
        for row, message in enumerate(self.document.messages):
            sender, receiver = self._rows(message)
            if sender != receiver:
                spans.append((abs(receiver - sender), row, min(sender, receiver)))
        for length, row, low in sorted(spans):
            message = self.document.messages[row]
            sender, receiver = self._rows(message)
            high = low + length
            block = self.blocks[row]
            facing = -self._offsets(high, row)[0] + self._offsets(low, row)[1]
            needed = max((block.width if block else 0.0) + 2 * LABEL_MARGIN * unit, shaft) + facing
            have = sum(gaps[low:high])
            if have < needed:
                share = (needed - have) / length
                for position in range(low, high):
                    gaps[position] += share
        xs = [0.0]
        for gap in gaps:
            xs.append(xs[-1] + gap)
        return xs

    def _frame_spans(self, xs: Sequence[float]) -> dict[int, tuple[float, float]]:
        """Each fragment's left and right, inner first so outer frames pad round them.

        A frame is as wide as the lifelines, bars and hooks its messages touch,
        plus its padding. Its condition is then wrapped to that width where it can
        be, so a long condition takes two lines rather than widening the frame
        past everything else and pushing the notes out with it.
        """
        unit = self.unit
        half = self.bar / 2
        canvas = self.theme.canvas.width
        ranges = {
            position: self._range(fragment)
            for position, fragment in enumerate(self.document.fragments)
        }
        # A frame may widen as far as the drawing already reaches without widening it.
        edge = max(
            xs[position] + max(box.width / 2, self._reach(position)[1])
            for position, box in enumerate(self.boxes)
        )
        spans: dict[int, tuple[float, float]] = {}
        for position in sorted(ranges, key=lambda f: (ranges[f][1] - ranges[f][0], -f)):
            first, last = ranges[position]
            lows: list[float] = []
            highs: list[float] = []
            for row in range(first, last + 1):
                sender, receiver = self._rows(self.document.messages[row])
                for participant in (sender, receiver):
                    offsets = self._offsets(participant, row)
                    lows.append(xs[participant] + min(offsets[0], -half))
                    highs.append(xs[participant] + max(offsets[1], half))
                if sender == receiver:
                    highs.append(xs[sender] + self._offsets(sender, row)[1] + self._hook_reach(row))
            for other, (left, right) in spans.items():
                if first <= ranges[other][0] and ranges[other][1] <= last:
                    lows.append(left)
                    highs.append(right)
            left = min(lows) - FRAME_PAD * unit
            right = max(highs) + FRAME_PAD * unit
            fragment = self.document.fragments[position]
            tab = self._tab_width(fragment.operator)
            reach = max(right, edge) - left - FRAME_PAD * unit
            room = max(reach - tab - LABEL_GAP * unit, canvas * 0.12)
            if fragment.text:
                self.guards[position] = self._wrap(
                    f"[{fragment.text}]", min(room, self.label_width)
                )
            room = max(reach - TAB_PAD * unit, canvas * 0.12)
            self.branch_blocks[position] = [
                self._wrap(f"[{branch.text}]" if branch.text else "", min(room, self.label_width))
                for branch in fragment.branches
            ]
            guard = self.guards[position]
            wanted = tab + (LABEL_GAP * unit + guard.width if guard else 0.0)
            for block in self.branch_blocks[position]:
                if block:
                    wanted = max(wanted, block.width + TAB_PAD * unit)
            spans[position] = (left, max(right, left + wanted + FRAME_PAD * unit))
        return spans

    def drawing(self) -> SequenceDrawing:
        unit = self.unit
        theme = self.theme
        document = self.document
        xs = self._columns()
        frame_spans = self._frame_spans(xs)
        primitives: list[Primitive] = []
        frames_below: list[Primitive] = []
        texts: list[Primitive] = []

        # Group frames sit round the heads, so their labels come first, above them.
        group_spans: list[tuple[float, float]] = []
        label_height = 0.0
        group_labels: list[TextBlock | None] = []
        for group in document.groups:
            members = sorted(self.index[member] for member in group.members)
            first, last = members[0], members[-1]
            reach_first, reach_last = self._reach(first), self._reach(last)
            left = xs[first] - max(self.boxes[first].width / 2, reach_first[0]) - GROUP_PAD * unit
            right = xs[last] + max(self.boxes[last].width / 2, reach_last[1]) + GROUP_PAD * unit
            group_spans.append((left, right))
            block = self._wrap(group.text, max(right - left - 2 * GROUP_PAD * unit, unit))
            group_labels.append(block)
            if block:
                label_height = max(label_height, block.height)
        heads_top = 0.0
        if document.groups:
            heads_top = (label_height + TAB_PAD * unit if label_height else 0.0) + GROUP_PAD * unit

        heads_bottom = heads_top + self.heads_height
        # A participant is its head, its lifeline and the bars on it; a message is
        # its arrow, its words and its note. Fragments and groups span several of
        # either, so they belong to none.
        # A participant's id is always written, even one that starts with `/`.
        heads = [
            Item(f"node:{participant.id}", id=participant.id)
            for participant in document.participants
        ]
        for position, box in enumerate(self.boxes):
            placed: Box = box.moved_to(xs[position] - box.width / 2, heads_bottom - box.height)
            primitives.extend(tagged(box_primitives(placed, theme, self.measurer), heads[position]))
            if position in self.actors:
                figure = stick_figure(xs[position], placed.y - FIGURE_GAP * unit, unit)
                primitives.extend(tagged(figure, heads[position]))

        # Rows, top to bottom.
        fragments = list(enumerate(document.fragments))
        ranges = {position: self._range(fragment) for position, fragment in fragments}
        starts: dict[int, list[int]] = {}
        ends: dict[int, list[int]] = {}
        for position, (first, last) in ranges.items():
            starts.setdefault(first, []).append(position)
            ends.setdefault(last, []).append(position)
        branches: dict[int, list[tuple[int, int]]] = {}
        for position, fragment in fragments:
            for number, branch in enumerate(fragment.branches):
                branches.setdefault(self.message_index[branch.at], []).append((position, number))

        label_size = theme.scale["label"]
        tab_height = theme.box.line_height * label_size + 2 * TAB_PAD * unit
        frame_top: dict[int, float] = {}
        frame_bottom: dict[int, float] = {}
        dividers: dict[tuple[int, int], float] = {}
        arrow_rows: list[tuple[float, float]] = []
        row_tops: list[float] = []

        y = heads_bottom + ROW_GAP * unit
        for row, message in enumerate(document.messages):
            for position in sorted(starts.get(row, ()), key=lambda f: (-ranges[f][1], f)):
                frame_top[position] = y
                guard = self.guards[position]
                header = max(tab_height, (guard.height if guard else 0.0) + 2 * TAB_PAD * unit)
                y += header + LABEL_GAP * unit
            for position, number in branches.get(row, ()):
                dividers[(position, number)] = y
                block = self.branch_blocks[position][number]
                y += TAB_PAD * unit + (block.height if block else 0.0) + LABEL_GAP * unit
            row_tops.append(y)
            block = self.blocks[row]
            height = block.height if block else 0.0
            sender, receiver = self._rows(message)
            if sender == receiver:
                top = y + LABEL_GAP * unit
                drop = max(height, HOOK_DROP * unit)
                arrow_rows.append((top, top + drop))
                ink = top + drop
            else:
                arrow = y + height + LABEL_GAP * unit
                arrow_rows.append((arrow, arrow))
                ink = arrow
            note = self.note_blocks[row]
            y = max(ink, y + (note.height if note else 0.0)) + ROW_GAP * unit
            closing = sorted(ends.get(row, ()), key=lambda f: (-ranges[f][0], -f))
            for position in closing:
                ink += FRAME_PAD * unit
                frame_bottom[position] = ink
            if closing:
                y = max(y, ink + ROW_GAP * unit)
        bottom = y

        # A fragment's tab is opaque: what stands under it — a lifeline, a bar's
        # side — stops at its edge, so the operator reads as a label over the
        # frame's corner rather than as words with lines through them.
        tabs = [
            (
                left,
                frame_top[position],
                left + self._tab_width(document.fragments[position].operator),
                frame_top[position] + tab_height,
            )
            for position, (left, _) in frame_spans.items()
        ]

        def upright(
            role: str,
            x: float,
            start: float,
            end: float,
            covered: list[tuple[float, float]],
            item: Item,
        ) -> None:
            """A vertical stroke at `x`, broken where `covered` or a tab stands on it."""
            cuts = covered + [(top, low) for left, top, right, low in tabs if left <= x <= right]
            for piece_start, piece_end in _uncovered(start, end, cuts):
                primitives.append(Path(role, points=((x, piece_start), (x, piece_end)), item=item))

        # Activation bars.
        bar_boxes: list[tuple[Activation, tuple[float, float, float, float]]] = []
        half = self.bar / 2
        for bar in self.bars:
            centre = xs[bar.participant] + bar.depth * half
            top = arrow_rows[bar.start][0] - BAR_OVERHANG * unit
            low = arrow_rows[bar.end][0] + BAR_OVERHANG * unit
            bar_boxes.append((bar, (centre - half, top, centre + half, low)))
        for bar, (left, top, right, low) in bar_boxes:
            owner = heads[bar.participant]
            primitives.append(Path(BAR, points=((left, top), (right, top)), item=owner))
            primitives.append(Path(BAR, points=((left, low), (right, low)), item=owner))
            upright(BAR, left, top, low, [], owner)
            covered = [
                (other_box[1], other_box[3])
                for other, other_box in bar_boxes
                if other.participant == bar.participant and other.depth > bar.depth
            ]
            upright(BAR, right, top, low, covered, owner)

        # Lifelines, broken where a bar stands on them.
        lifelines: dict[str, float] = {}
        for position, participant in enumerate(document.participants):
            x = xs[position]
            lifelines[participant.id] = x
            covered = [(box[1], box[3]) for bar, box in bar_boxes if bar.participant == position]
            upright(theme.sequence.lifeline, x, heads_bottom, bottom, covered, heads[position])

        # Messages and their labels.
        arrows: list[tuple[tuple[float, float], ...]] = []
        label_boxes: list[tuple[float, float, float, float] | None] = []
        rights: list[float] = []
        said = [
            Item(
                f"edge:{row}",
                (message.source, message.target),
                id=message.id or f"{message.source}->{message.target}",
                derived=not message.id,
            )
            for row, message in enumerate(document.messages)
        ]
        for row, message in enumerate(document.messages):
            sender, receiver = self._rows(message)
            block = self.blocks[row]
            top, low = arrow_rows[row]
            if sender == receiver:
                start = xs[sender] + self._offsets(sender, row)[1]
                bend = start + HOOK * unit
                points: tuple[tuple[float, float], ...] = (
                    (start, top),
                    (bend, top),
                    (bend, low),
                    (start, low),
                )
                label_box: tuple[float, float, float, float] | None = None
                if block:
                    left = bend + LABEL_GAP * unit
                    label_top = top + (low - top - block.height) / 2
                    texts.extend(
                        tagged(_lines(block, left, label_top, message.role, "start"), said[row])
                    )
                    label_box = (left, label_top, left + block.width, label_top + block.height)
                    rights.append(left + block.width)
                rights.append(bend)
            else:
                rightward = receiver > sender
                start = xs[sender] + self._offsets(sender, row)[1 if rightward else 0]
                end = xs[receiver] + self._offsets(receiver, row)[0 if rightward else 1]
                points = ((start, top), (end, top))
                label_box = None
                if block:
                    middle = (start + end) / 2
                    label_top = top - LABEL_GAP * unit - block.height
                    texts.extend(
                        tagged(_lines(block, middle, label_top, message.role, "middle"), said[row])
                    )
                    label_box = (
                        middle - block.width / 2,
                        label_top,
                        middle + block.width / 2,
                        label_top + block.height,
                    )
            arrows.append(points)
            label_boxes.append(label_box)
            route = Route(message.source, message.target, message.role, points)
            primitives.extend(tagged(edge_primitives(route, theme), said[row]))

        frame_boxes = {
            position: (left, frame_top[position], right, frame_bottom[position])
            for position, (left, right) in frame_spans.items()
        }
        for position, fragment in fragments:
            left, top, right, low = frame_boxes[position]
            frames_below.append(Path(FRAME, points=_outline(left, top, right, low)))
            tab_width = self._tab_width(fragment.operator)
            cut = TAB_CUT * unit
            frames_below.append(
                Path(
                    FRAME,
                    points=(
                        (left, top + tab_height),
                        (left + tab_width - cut, top + tab_height),
                        (left + tab_width, top + tab_height - cut),
                        (left + tab_width, top),
                    ),
                )
            )
            operator = self._wrap(f"**{fragment.operator}**", self.label_width)
            assert operator is not None  # noqa: S101 - type narrowing only
            text_top = top + TAB_PAD * unit
            texts.extend(_lines(operator, left + TAB_PAD * unit, text_top, FRAME, "start"))
            guard = self.guards[position]
            if guard:
                texts.extend(
                    _lines(guard, left + tab_width + LABEL_GAP * unit, text_top, FRAME, "start")
                )
            for number, block in enumerate(self.branch_blocks[position]):
                at = dividers[(position, number)]
                frames_below.append(Path(DIVIDER, points=((left, at), (right, at))))
                if block:
                    texts.extend(
                        _lines(block, left + TAB_PAD * unit, at + TAB_PAD * unit, FRAME, "start")
                    )

        # Group frames, round the heads and down past the last row.
        group_boxes: list[tuple[float, float, float, float]] = []
        for (left, right), block in zip(group_spans, group_labels, strict=True):
            low = bottom + GROUP_PAD * unit / 2
            group_boxes.append((left, 0.0, right, low))
            if theme.frames.tone:
                frames_below.append(
                    Polygon(
                        GROUP,
                        points=((left, 0.0), (right, 0.0), (right, low), (left, low)),
                        fill="solid",
                        fill_colour="currentColor",
                        fill_opacity=theme.frames.tone,
                        region=True,
                    )
                )
            frames_below.append(Path(GROUP, points=_outline(left, 0.0, right, low)))
            if block:
                texts.extend(_lines(block, left + GROUP_PAD * unit, TAB_PAD * unit, GROUP, "start"))

        # Notes: one column, right of everything else, each on its message's row.
        extents_right = [
            xs[position] + max(box.width / 2, self._reach(position)[1])
            for position, box in enumerate(self.boxes)
        ]
        extents_right += rights
        extents_right += [box[2] for box in frame_boxes.values()]
        extents_right += [box[2] for box in group_boxes]
        extents_left = [
            xs[position] - max(box.width / 2, self._reach(position)[0])
            for position, box in enumerate(self.boxes)
        ]
        extents_left += [box[0] for box in frame_boxes.values()]
        extents_left += [box[0] for box in group_boxes]
        right_edge = max(extents_right)
        notes: float | None = None
        if any(self.note_blocks):
            notes = right_edge + 3 * LABEL_MARGIN * unit
            for row, block in enumerate(self.note_blocks):
                if block:
                    texts.extend(
                        tagged(_lines(block, notes, row_tops[row], NOTE, "start"), said[row])
                    )
                    right_edge = max(right_edge, notes + block.width)
        left_edge = min(extents_left)
        height = max([bottom] + [box[3] for box in group_boxes])

        shift = -left_edge
        everything = [*frames_below, *primitives, *texts]
        scene = Scene(
            width=right_edge - left_edge,
            height=height,
            primitives=tuple(moved(primitive, shift, 0.0) for primitive in everything),
            title=document.title,
            description=document.description,
        )

        def across(box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
            return box[0] + shift, box[1], box[2] + shift, box[3]

        return SequenceDrawing(
            scene=scene,
            lifelines={name: x + shift for name, x in lifelines.items()},
            arrows=tuple(tuple((x + shift, y) for x, y in points) for points in arrows),
            bars=tuple((bar, across(box)) for bar, box in bar_boxes),
            frames=tuple(across(frame_boxes[position]) for position, _ in fragments),
            groups=tuple(across(box) for box in group_boxes),
            labels=tuple(across(box) if box else None for box in label_boxes),
            notes=None if notes is None else notes + shift,
        )

    def _tab_width(self, operator: str) -> float:
        size = self.theme.scale["label"]
        text = self.measurer.measure(operator, self.theme.font.default, size, "bold").width
        return text + 2 * TAB_PAD * self.unit + TAB_CUT * self.unit


def stick_figure(x: float, bottom: float, unit: float) -> list[Primitive]:
    """UML's actor, standing on `bottom` and centred on `x`: a round head, a body,
    arms out level a little below the neck, and two legs from the hip."""
    head = FIGURE_HEAD * unit
    feet = bottom
    hip = feet - FIGURE_LEGS * unit
    neck = hip - FIGURE_BODY * unit
    centre = neck - head
    arms = neck + FIGURE_BODY * unit * 0.3
    half = FIGURE_WIDTH * unit / 2
    stride = FIGURE_LEGS * unit * 0.6
    return [
        Ellipse(FIGURE_HEAD_ROLE, cx=x, cy=centre, rx=head, ry=head),
        Path(FIGURE, points=((x, neck), (x, hip))),
        Path(FIGURE, points=((x - half, arms), (x + half, arms))),
        Path(FIGURE, points=((x - stride, feet), (x, hip), (x + stride, feet))),
    ]


def _outline(
    left: float, top: float, right: float, bottom: float
) -> tuple[tuple[float, float], ...]:
    """A rectangle as one open path, starting and ending mid-way along its top.

    Not a closed `Path`: the emitter fills a closed figure in an edge role, which
    is what an arrow head is. Starting mid-edge keeps the join off the corners.
    """
    middle = (left + right) / 2
    return (
        (middle, top),
        (right, top),
        (right, bottom),
        (left, bottom),
        (left, top),
        (middle, top),
    )


def _uncovered(
    start: float, end: float, covered: Sequence[tuple[float, float]]
) -> list[tuple[float, float]]:
    """The pieces of `start`…`end` that no interval in `covered` overlaps."""
    pieces: list[tuple[float, float]] = []
    cursor = start
    for low, high in sorted(covered):
        if high <= cursor:
            continue
        if low > cursor:
            pieces.append((cursor, min(low, end)))
        cursor = max(cursor, high)
        if cursor >= end:
            break
    if cursor < end:
        pieces.append((cursor, end))
    return [(low, high) for low, high in pieces if high - low > 0.5]


def _lines(block: TextBlock, x: float, top: float, role: str, anchor: str) -> list[TextLine]:
    """A wrapped block as one `TextLine` per line from `top` down, anchored at `x`."""
    lines: list[TextLine] = []
    for index, line in enumerate(block.lines):
        spans = tuple(
            TextSpan(text=span.text, font=span.font, weight=span.weight)
            for span in line.spans
            if span.text
        )
        if spans:
            lines.append(
                TextLine(
                    role,
                    x=x,
                    y=top + block.baseline(index),
                    spans=spans,
                    level="label",
                    anchor=anchor,
                )
            )
    return lines


# ---------------------------------------------------------------------------
# Text: lifelines as columns, messages as rows
# ---------------------------------------------------------------------------

#: The stick figure an `actor` participant is drawn as, over its name.
TEXT_FIGURE: Final = ("o", "/|\\")

#: Cells between two heads, and between a label and the lifelines at its ends.
TEXT_GAP: Final = 2

#: How far right of its lifeline a message to itself turns back, in cells.
TEXT_HOOK: Final = 3


def sequence_text(document: Document, width: int, charset: str) -> str:
    """A `sequence` as plain text: a column per participant, a row per message.

    The layout's own topology: participants left to right in the order written,
    messages top to bottom, columns as far apart as their labels need (each
    message, shortest span first, widens the gaps it crosses evenly), and the
    activation bars `activations` infers drawn heavy on the lifeline. A call is
    `──▶`, a reply `◁┄┄`, an async message `──▷`, a `strong` one `━━▶`. A
    fragment is a frame round its rows with its operator and guard on the top
    edge; a group of lifelines is a bracket over its heads; a note is written
    right of the drawing, on its message's rows.

    Like the SVG, a diagram too wide is tried again with its heads, labels and
    notes wrapped narrower, at spaces, before it is refused — one at a time, the
    widest first, so a label is wrapped only when the width needs it to be.

    Raises:
        FitError: not even the narrowest wrap fits `width`, naming the longest label.
    """
    limits: dict[str, int] = {}
    settled: set[str] = set()
    lines, needed, sizes = _sequence_lines(document, charset, limits)
    while needed > width:
        candidates = [
            (size, pointer)
            for pointer, size in sizes.items()
            if size > TEXT_NARROWEST and pointer not in settled
        ]
        if not candidates:
            raise _too_wide(document, charset, needed, width)
        size, pointer = max(candidates)
        limits[pointer] = size - 1
        lines, needed, sizes = _sequence_lines(document, charset, limits)
        if sizes[pointer] >= size:
            # One word as wide as the line: nothing narrower to break it at.
            settled.add(pointer)
            limits[pointer] = size
            lines, needed, sizes = _sequence_lines(document, charset, limits)
    # Undo every wrap the fit turned out not to need, longest text first.
    for pointer in sorted(limits, key=lambda key: -limits[key]):
        relaxed = {key: limit for key, limit in limits.items() if key != pointer}
        trial, wide, _ = _sequence_lines(document, charset, relaxed)
        if wide <= width:
            limits, lines = relaxed, trial
    return finished(lines + caption_lines(document.caption, width, charset))


#: The narrowest a head, a label or a note is wrapped to, in cells.
TEXT_NARROWEST: Final = 10


def _loose(lines: Sequence[str], limit: int | None) -> list[str]:
    """`lines` broken at spaces to at most `limit` cells; a longer word keeps its own line."""
    if limit is None:
        return list(lines)
    out: list[str] = []
    for text in lines:
        line = ""
        for word in text.split(" "):
            if not word:
                continue
            candidate = f"{line} {word}" if line else word
            if line and cells(candidate) > limit:
                out.append(line)
                line = word
            else:
                line = candidate
        out.append(line)
    return out


def _sequence_lines(
    document: Document, charset: str, limits: Mapping[str, int]
) -> tuple[list[str], int, dict[str, int]]:
    """The drawing with each text wrapped to its limit, by pointer, and how wide it came out.

    Also returns each wrappable text's widest line, by pointer, so the caller
    can choose which to wrap next.
    """
    count = len(document.participants)
    index = {participant.id: position for position, participant in enumerate(document.participants)}
    rows_of = {message.id: row for row, message in enumerate(document.messages) if message.id}

    # -- heads ----------------------------------------------------------------
    names = [
        _loose(
            label_lines(participant.text, charset, f"/participants/{position}/text"),
            limits.get(f"/participants/{position}/text"),
        )
        for position, participant in enumerate(document.participants)
    ]
    inner = [max(cells(line) for line in lines) for lines in names]
    groups = [
        (sorted(index[member] for member in group.members), position, group)
        for position, group in enumerate(document.groups)
    ]
    titles = [
        spelt(plain(group.text), charset, f"/groups/{position}/text")
        for position, group in enumerate(document.groups)
    ]
    for members, position, _ in groups:
        if len(members) == 1:
            inner[members[0]] = max(inner[members[0]], cells(titles[position]) + 2)
    heads: list[list[str]] = []
    for position, participant in enumerate(document.participants):
        if participant.role == ACTOR:
            heads.append(
                [
                    *(centred(line, inner[position]) for line in TEXT_FIGURE),
                    *(centred(line, inner[position]) for line in names[position]),
                ]
            )
        else:
            heads.append(
                boxed(names[position], participant.role, charset, inner[position], "centre")
            )
    head_width = [max(cells(line) for line in lines) for lines in heads]
    left_half = [(wide - 1) // 2 for wide in head_width]
    right_half = [wide - 1 - half for wide, half in zip(head_width, left_half, strict=True)]

    # -- columns: each gap as wide as the heads, then as the labels need -------
    gaps = [right_half[i] + left_half[i + 1] + TEXT_GAP for i in range(count - 1)]
    labels = [
        _loose(
            [" ".join(label_lines(message.text, charset, f"/messages/{row}/text"))],
            limits.get(f"/messages/{row}/text"),
        )
        if message.text
        else []
        for row, message in enumerate(document.messages)
    ]
    notes = [
        _loose(
            [" ".join(label_lines(message.note, charset, f"/messages/{row}/note"))],
            limits.get(f"/messages/{row}/note"),
        )
        if message.note
        else []
        for row, message in enumerate(document.messages)
    ]
    reach = [max((cells(line) for line in lines), default=0) for lines in labels]
    needs: list[tuple[int, int, int]] = []
    for row, message in enumerate(document.messages):
        low, high = sorted((index[message.source], index[message.target]))
        if low != high:
            needs.append((low, high, max(reach[row] + 2 * TEXT_GAP, 4)))
        elif low < count - 1:
            needs.append((low, low + 1, TEXT_HOOK + 2 + reach[row] + TEXT_GAP))
    for members, position, _ in groups:
        if len(members) > 1:
            first, last = members[0], members[-1]
            wanted = cells(titles[position]) + 6 - left_half[first] - right_half[last]
            needs.append((first, last, wanted))
    for low, high, need in sorted(needs, key=lambda entry: entry[1] - entry[0]):
        short = need - sum(gaps[low:high])
        if short > 0:
            share, odd = divmod(short, high - low)
            for gap in range(low, high):
                gaps[gap] += share + (1 if gap - low < odd else 0)
    xs = [left_half[0]]
    for gap in gaps:
        xs.append(xs[-1] + gap)

    # -- rows -----------------------------------------------------------------
    spans = [(rows_of[fragment.start], rows_of[fragment.end]) for fragment in document.fragments]

    def inside(outer: int, inner: int) -> bool:
        """Whether fragment `inner` is framed inside fragment `outer`."""
        (first, last), (start, end) = spans[outer], spans[inner]
        same = (first, last) == (start, end)
        return outer != inner and first <= start and end <= last and (not same or outer < inner)

    depth = [sum(1 for outer in range(len(spans)) if inside(outer, p)) for p in range(len(spans))]
    top_rows = (1 if groups else 0) + max(len(lines) for lines in heads)
    layout: list[tuple[str, int, int]] = []
    for row in range(len(document.messages)):
        for position in sorted(
            (p for p, (start, _) in enumerate(spans) if start == row), key=lambda p: depth[p]
        ):
            layout.append(("top", position, 0))
        for position, fragment in enumerate(document.fragments):
            for number, branch in enumerate(fragment.branches):
                if rows_of[branch.at] == row:
                    layout.append(("else", position, number))
        for number in range(max(len(labels[row]), len(notes[row]) - 1, 1)):
            layout.append(("label", row, number))
        layout.append(("arrow", row, 0))
        for position in sorted(
            (p for p, (_, end) in enumerate(spans) if end == row), key=lambda p: -depth[p]
        ):
            layout.append(("bottom", position, 0))
    at = {entry: top_rows + number for number, entry in enumerate(layout)}
    last_row = top_rows + len(layout)

    # -- frames, innermost first, each clear of what it holds -----------------
    extent: dict[int, tuple[int, int]] = {}
    for position in sorted(range(len(spans)), key=lambda p: -depth[p]):
        start, end = spans[position]
        involved = [
            index[participant]
            for message in document.messages[start : end + 1]
            for participant in (message.source, message.target)
        ]
        low, high = min(involved), max(involved)
        left, right = xs[low] - TEXT_GAP, xs[high] + TEXT_GAP
        for row in range(start, end + 1):
            message = document.messages[row]
            if message.source == message.target:
                hook = xs[index[message.source]] + TEXT_HOOK + 2 + reach[row] + 1
                right = max(right, hook)
        for other, (first, last) in extent.items():
            if inside(position, other):
                left, right = min(left, first - TEXT_GAP), max(right, last + TEXT_GAP)
        fragment = document.fragments[position]
        right = max(
            right, left + cells(_tab(fragment.operator, fragment.text, charset, position)) + 5
        )
        for number, branch in enumerate(fragment.branches):
            if branch.text:
                guard = _guard(branch.text, charset, f"/fragments/{position}/else/{number}/text")
                right = max(right, left + cells(guard) + 5)
        while left in xs:
            left -= 1
        while right in xs:
            right += 1
        extent[position] = (left, right)
    shift = max([0, *(-left for left, _ in extent.values())])
    xs = [x + shift for x in xs]
    extent = {position: (left + shift, right + shift) for position, (left, right) in extent.items()}

    grid = Grid(charset)
    # Group brackets over the heads.
    for members, position, _ in groups:
        first, last = members[0], members[-1]
        left = xs[first] - left_half[first]
        right = xs[last] + right_half[last]
        grid.horizontal(0, left, right, "dashed")
        grid.arm(0, left, "s", "dashed")
        grid.arm(0, right, "s", "dashed")
        grid.text(0, left + 2, f" {titles[position]} ")
    # Heads, bottom-aligned, and the lifelines under them.
    for position, lines in enumerate(heads):
        top = top_rows - len(lines)
        left = xs[position] - left_half[position]
        for offset, line in enumerate(lines):
            grid.text(top + offset, left, line)
        grid.vertical(xs[position], top_rows, last_row)
        if document.participants[position].role != ACTOR:
            grid.text(
                top_rows - 1,
                xs[position],
                box_glyphs(document.participants[position].role, charset).down,
            )
            grid.arm(top_rows, xs[position], "n")
    for bar in activations(document):
        grid.vertical(
            xs[bar.participant], at[("arrow", bar.start, 0)], at[("arrow", bar.end, 0)], "heavy"
        )
    # Frames.
    for position, (left, right) in extent.items():
        top, bottom = at[("top", position, 0)], at[("bottom", position, 0)]
        grid.horizontal(top, left, right)
        grid.horizontal(bottom, left, right)
        grid.vertical(left, top, bottom)
        grid.vertical(right, top, bottom)
        fragment = document.fragments[position]
        grid.text(top, left + 2, f" {_tab(fragment.operator, fragment.text, charset, position)} ")
        for number, branch in enumerate(fragment.branches):
            row = at[("else", position, number)]
            grid.horizontal(row, left, right, "dashed")
            for side in (left, right):
                grid.arm(row, side, "n")
                grid.arm(row, side, "s")
            if branch.text:
                guard = _guard(branch.text, charset, f"/fragments/{position}/else/{number}/text")
                grid.text(row, left + 2, f" {guard} ")
    # Messages.
    for row, message in enumerate(document.messages):
        source, target = xs[index[message.source]], xs[index[message.target]]
        label_row, arrow_row = at[("label", row, 0)], at[("arrow", row, 0)]
        style = line_style(message.role)
        if source == target:
            grid.horizontal(label_row, source, source + TEXT_HOOK, style)
            grid.vertical(source + TEXT_HOOK, label_row, arrow_row, style)
            grid.arm(label_row, source + TEXT_HOOK, "w", style)
            grid.arm(arrow_row, source + TEXT_HOOK, "w", style)
            tip = head(message.role, charset, rightward=False)
            grid.horizontal(arrow_row, source + cells(tip) + 1, source + TEXT_HOOK, style)
            grid.text(arrow_row, source + 1, tip)
            for offset, line in enumerate(labels[row]):
                grid.text(label_row + offset, source + TEXT_HOOK + 2, line)
        else:
            rightward = target > source
            tip = head(message.role, charset, rightward)
            if rightward:
                grid.horizontal(arrow_row, source, target - cells(tip) - 1, style)
                grid.text(arrow_row, target - cells(tip), tip)
            else:
                grid.horizontal(arrow_row, target + cells(tip) + 1, source, style)
                grid.text(arrow_row, target + 1, tip)
            for offset, line in enumerate(labels[row]):
                grid.text(label_row + offset, min(source, target) + TEXT_GAP, line)
    drawing = grid.width
    for row in range(len(document.messages)):
        for offset, line in enumerate(notes[row]):
            grid.text(at[("label", row, 0)] + offset, drawing + TEXT_GAP, line)
    lines = grid.lines()
    sizes = {
        **{
            f"/participants/{position}/text": max(cells(line) for line in name)
            for position, name in enumerate(names)
        },
        **{
            f"/messages/{row}/text": max(cells(line) for line in label)
            for row, label in enumerate(labels)
            if label
        },
        **{
            f"/messages/{row}/note": max(cells(line) for line in note)
            for row, note in enumerate(notes)
            if note
        },
    }
    return lines, max(cells(line) for line in lines), sizes


def _tab(operator: str, text: str, charset: str, position: int) -> str:
    """A fragment's tab as text: its operator, then its guard in brackets."""
    if not text:
        return operator
    return f"{operator} {_guard(text, charset, f'/fragments/{position}/text')}"


def _guard(text: str, charset: str, pointer: str) -> str:
    """A guard as the SVG writes it: in brackets."""
    return f"[{spelt(plain(text), charset, pointer)}]"


def _too_wide(document: Document, charset: str, needed: int, width: int) -> FitError:
    """The refusal for a sequence too wide: at its longest label, or its widest name."""
    texts = [
        (cells(" ".join(label_lines(message.text, charset))), f"/messages/{row}/text", message.text)
        for row, message in enumerate(document.messages)
    ] + [
        (cells(" ".join(label_lines(message.note, charset))), f"/messages/{row}/note", message.note)
        for row, message in enumerate(document.messages)
    ]
    _, pointer, text = max(texts, key=lambda entry: entry[0])
    return too_wide(
        pointer,
        f"{len(document.participants)} lifelines, with {plain(text)!r} the longest label,",
        needed,
        width,
    )


__all__ = [
    "Activation",
    "SequenceDrawing",
    "activations",
    "sequence_drawing",
    "sequence_scene",
    "sequence_text",
    "stick_figure",
]
