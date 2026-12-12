"""Groups: a box drawn around other boxes, with its own caption.

The schema has declared `groups` since v1 and the theme has had a `group` role
since v1 — dashed, unfilled, rectangular — and nothing drew either. This module
is what was missing between them.

**A group is not a kind.** It is a container over the graph kinds, so a `flow`
or a `tree` gains one by naming members, and everything else about the drawing
is unchanged. That is the whole reason this is cheap: the boxes are still sized
by their own text, the engine still places them, routing still joins them.

**Nesting is layout inside layout.** Each group lays its own members out on its
own, comes back with an extent, and is handed to its parent's layout as a single
node of that size. Which means a group's contents are placed before the group
itself is, and the whole tree is then translated into place in one pass. Two
consequences worth knowing:

* **Direction is chosen per level.** A group of three peers may run across while
  the diagram around it runs down, because `best_layout` is asked at every
  level. That is usually what the reader wants and always what the width wants.
* **An edge is lifted to the level it crosses.** An edge from a node inside one
  group to a node inside another is, to the layout that contains both, an edge
  between those two groups. It is only ever *drawn* between the real endpoints —
  the lifting decides ranks, not geometry.

**Only leaves obstruct.** Routing is given the leaf boxes and not the frames,
because an edge that ends inside a group has to cross that group's border to get
there, and a frame that blocked it would make the diagram undrawable rather than
tidy. The cost is that an edge may clip a frame it has no business in; the
alternative — per-edge obstacle sets — buys less than it complicates, and the
corpus this was built for does not contain the case.

**A frame still obstructs nothing and is now somewhere an edge may end.** Those
are two questions about a box, not one, and R5-2 is what made the difference
load-bearing: an edge may name a group, for the relation that belongs to the
whole container rather than to any one box inside it. `frame_anchors` hands the
frames to routing as endpoints only — see it, and `routing.route_edges`'s
`anchors`. An edge between a container and something already inside it is
refused by the schema, because it would leave a border and arrive within it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from types import MappingProxyType
from typing import Final

from drawspec.errors import DrawspecError
from drawspec.geometry import Box, size_box
from drawspec.kinds.common import text_runs
from drawspec.layout import (
    LayeredEngine,
    Layout,
    LayoutEdge,
    LayoutNode,
    Placement,
    Spacing,
    best_layout,
)
from drawspec.routing import Obstacle
from drawspec.scene import Primitive, Rect
from drawspec.schema import Document
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme

#: The role a group frame and its caption are drawn in. One of the theme's
#: declared node roles, so a consumer theme can restyle a container without
#: knowing this module exists.
GROUP_ROLE: Final = "group"

#: The type level a group caption is set at. `body`, like every other label in
#: every other kind — a caption that announced itself at heading size would be
#: the pyramid mistake in a new place.
GROUP_LEVEL: Final = "body"

#: How many times a level too wide for its canvas packs its groups again, each
#: time narrower: see `arrange`. Each round is a whole re-layout of the groups
#: below, and only a level that does not fit pays for more than one; the
#: Kubernetes cluster that prompted it fits on the second.
NARROWING_ROUNDS: Final = 6


@dataclass(frozen=True)
class Frame:
    """One group, drawn: its outline, and the caption band across its top."""

    id: str
    x: float
    y: float
    width: float
    height: float
    caption: Box | None
    depth: int
    """How many frames enclose this one. Zero for a top-level group."""

    region_of: str = ""
    """For an orthogonal region: its composite's id. A region draws no frame; its
    composite draws the dashed line between it and the next."""

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    def moved(self, dx: float, dy: float) -> Frame:
        return Frame(
            id=self.id,
            x=self.x + dx,
            y=self.y + dy,
            width=self.width,
            height=self.height,
            caption=(
                None
                if self.caption is None
                else self.caption.moved_to(self.caption.x + dx, self.caption.y + dy)
            ),
            depth=self.depth,
            region_of=self.region_of,
        )


@dataclass(frozen=True)
class Nesting:
    """Who contains whom, resolved once and asked many times."""

    members: Mapping[str, tuple[str, ...]]
    """Direct members of each group, in the order the author wrote them."""

    parent: Mapping[str, str]
    """The group each id sits directly inside. Absent for a top-level id."""

    groups: frozenset[str] = field(default_factory=frozenset)

    regions: frozenset[str] = field(default_factory=frozenset)
    """The groups that are a composite state's orthogonal regions."""

    @property
    def roots(self) -> tuple[str, ...]:
        """Nothing contains these, in the order the document declares them.

        A loose node sits where it was written. A group has no position of its
        own — `groups` is a second array, not a place in `nodes` — so it sits
        where its **earliest member** was written, wherever in its member list
        that one appears. Ordering on `members[0]` instead would tie a group's
        place among its siblings to which of its own members it happens to list
        first, so reordering the inside of a container would move the container;
        the earliest position its content occupies does not move.

        Iterating `groups` instead of sorting would be iterating a `frozenset`
        of strings — an order that changes with the interpreter's hash seed, so
        the same document rendered twice could differ.
        """
        positions = {node: index for index, node in enumerate(self._nodes)}

        def declared(identifier: str) -> tuple[int, str]:
            if identifier in positions:
                return (positions[identifier], identifier)
            buried = [
                positions[member] for member in self.descendants(identifier) if member in positions
            ]
            return (min(buried, default=len(positions)), identifier)

        roots = [
            identifier
            for identifier in (*self.groups, *self._nodes)
            if identifier not in self.parent
        ]
        return tuple(sorted(roots, key=declared))

    _nodes: tuple[str, ...] = ()

    def descendants(self, identifier: str) -> tuple[str, ...]:
        """Every id under `identifier`, groups included, depth first."""
        found: list[str] = []
        for member in self.members.get(identifier, ()):
            found.append(member)
            found.extend(self.descendants(member))
        return tuple(found)

    def lift(self, identifier: str, level: frozenset[str]) -> str | None:
        """The ancestor of `identifier` that belongs to `level`, if any.

        This is what turns an edge between two deeply-buried nodes into an edge
        the layout at some level can rank: walk up until the level recognises
        you.
        """
        current: str | None = identifier
        while current is not None:
            if current in level:
                return current
            current = self.parent.get(current)
        return None


def nesting_of(document: Document) -> Nesting:
    """Read the document's groups into a containment tree.

    Raises:
        DrawspecError: a member is claimed by two groups, or the groups form a
            cycle. Both are documents drawspec cannot draw rather than documents
            it draws badly, and the message says which id is at fault.
    """
    identifiers = {node.id for node in document.nodes}
    groups = {group.id for group in document.groups}
    members: dict[str, tuple[str, ...]] = {}
    parent: dict[str, str] = {}
    for group in document.groups:
        members[group.id] = tuple(group.members)
        for member in group.members:
            if member in parent:
                raise DrawspecError(
                    f"{member!r} is a member of both {parent[member]!r} and {group.id!r}. "
                    f"A box sits inside one container or none."
                )
            if member not in identifiers and member not in groups:
                raise DrawspecError(
                    f"{member!r} is a member of group {group.id!r} but is neither a node "
                    f"nor a group in this document"
                )
            parent[member] = group.id

    for identifier in groups:
        seen: set[str] = set()
        current: str | None = identifier
        while current is not None:
            if current in seen:
                raise DrawspecError(
                    f"group {identifier!r} contains itself, by way of {sorted(seen)}"
                )
            seen.add(current)
            current = parent.get(current)

    return Nesting(
        members=members,
        parent=parent,
        groups=frozenset(groups),
        regions=frozenset(group.id for group in document.groups if group.region),
        _nodes=tuple(node.id for node in document.nodes),
    )


@dataclass(frozen=True)
class Arrangement:
    """One level laid out: where its members went, and how big that came out."""

    layout: Layout
    """This level's own layout — kept whole, so ranks and reversed edges survive."""

    places: Mapping[str, Placement]
    """Leaf id → placement, flattened out of every level, in this level's
    coordinates. A group's own frame is in `frames`, not here: routing joins
    boxes, and a container is not one."""

    frames: tuple[Frame, ...]

    directions: Mapping[str, str] = MappingProxyType({})
    """Leaf id → the direction of the level it was laid out in. A group lays out
    its own members and may choose a different direction from the level above,
    so a question about which way one box's neighbours sit is asked here."""

    @property
    def width(self) -> float:
        return self.layout.width

    @property
    def height(self) -> float:
        return self.layout.height

    @property
    def direction(self) -> str:
        return self.layout.direction


def arrange(
    level: Sequence[str],
    nesting: Nesting,
    edges: Sequence[tuple[str, str]],
    boxes: Mapping[str, Box],
    captions: Mapping[str, Box],
    theme: Theme,
    spacing: Spacing,
    max_width: float,
    prefer: str,
    entered: frozenset[str] = frozenset(),
    depth: int = 0,
    centre: str = "",
    max_height: float = 0.0,
    room: Mapping[str, float] = MappingProxyType({}),
    turning: Mapping[str, tuple[str, ...]] = MappingProxyType({}),
) -> Arrangement:
    """Lay out one level, laying out any group in it first.

    The recursion is the whole design: a group is sized by arranging its own
    members, and is then just a node of that size to the level above.

    `room` is extra width kept clear on each side of a group's contents — a
    composite state's region holds its return transitions and their labels
    inside its own dividers, where a plain frame lets them run outside.

    `max_height` is a ceiling on the whole drawing, passed to the direction
    choice — see `layout.base.best_layout`. It is *not* divided among nested
    levels: a group's contents are as tall as they are, and the level above then
    fits or does not. Only the top level's choice can be steered by it, which is
    the one an author asking for a wide drawing means.

    `turning` are the boxes that lie across the flow whichever way it runs (a
    state machine's fork and join bars: see `LayoutNode.turns`), each with the
    ids its arrows fan out to or in from. When those all sit in one group of
    this level, the bar is laid out as wide as that group, so the room it needs
    to reach over each of them is kept clear of its neighbours.
    """
    pad = theme.box.padding
    here = frozenset(level)
    lifted: set[tuple[str, str]] = set()
    for source, target in edges:
        up_source = nesting.lift(source, here)
        up_target = nesting.lift(target, here)
        if up_source is not None and up_target is not None and up_source != up_target:
            lifted.add((up_source, up_target))

    # Each group first gets the whole width to pack its members into. That is
    # right while the groups end up one under another, and wrong as soon as an
    # arrow puts two of them side by side: a control plane with an arrow to
    # each of two worker nodes ranks the nodes together, each packed as if it
    # were alone on the sheet, and the drawing needed 1072 on a 640 canvas in
    # both directions — the arrow had, in effect, undone the packing. So a
    # level that comes out too wide gives the groups in its too-wide ranks less
    # room, in proportion to what they took, and packs them again; it stops
    # when the level fits or when a round makes it no narrower, and keeps the
    # narrowest it saw.
    budgets = {
        identifier: max_width - pad.horizontal * 2
        for identifier in level
        if identifier in nesting.groups
    }
    best: tuple[Layout, dict[str, Arrangement]] | None = None
    for _ in range(NARROWING_ROUNDS):
        inner: dict[str, Arrangement] = {}
        sizes: dict[str, tuple[float, float]] = {}
        for identifier in level:
            if identifier in nesting.groups:
                sub = arrange(
                    nesting.members[identifier],
                    nesting,
                    edges,
                    boxes,
                    captions,
                    theme,
                    spacing,
                    budgets[identifier],
                    prefer,
                    entered,
                    # A region is part of its composite, not a frame inside it: what
                    # it holds is washed as one step in from the composite.
                    depth if identifier in nesting.regions else depth + 1,
                    centre,
                    room=room,
                    turning=turning,
                )
                inner[identifier] = sub
                caption = captions.get(identifier)
                top, bottom = _insets(
                    caption, theme, spacing, identifier in entered and prefer != "right"
                )
                sizes[identifier] = (
                    max(
                        sub.width + pad.horizontal + room.get(identifier, 0.0) * 2,
                        (caption.width + pad.horizontal) if caption else 0.0,
                    ),
                    sub.height + top + bottom,
                )
            else:
                box = boxes[identifier]
                sizes[identifier] = (box.width, box.height)

        engine = LayeredEngine(spacing=spacing)
        nodes = [
            LayoutNode(
                id=i,
                width=_bar_reach(i, turning, nesting, here, inner, sizes),
                height=sizes[i][1],
                turns=i in turning,
            )
            for i in level
        ]
        ranked = [LayoutEdge(source=s, target=t) for s, t in sorted(lifted)]
        if level and all(identifier in nesting.regions for identifier in level):
            layout = _regions_layout(level, sizes, spacing, max_width, across=prefer != "right")
        else:
            layout = best_layout(
                engine,
                nodes,
                ranked,
                max_width=max_width,
                prefer=prefer,
                centre=centre,
                max_height=max_height,
            )
        if best is not None and layout.width >= best[0].width:
            break  # narrower budgets bought nothing: the groups cannot pack tighter
        best = (layout, inner)
        if layout.width <= max_width or not inner:
            break
        # Which groups give way is read off the preferred direction, the one the
        # level will take once it fits: when nothing fits `best_layout` hands back
        # whichever direction is narrower, and across, every group adds width.
        probe = layout
        if layout.direction != prefer and ranked:
            probe = replace(engine.layout(nodes, ranked, prefer), direction=prefer)
        shares = _shares(probe, max_width)
        if not shares.keys() & inner.keys():
            shares = {identifier: max_width / layout.width for identifier in inner}
        budgets = {
            identifier: min(budgets[identifier], sub.width * shares[identifier])
            if identifier in shares
            else budgets[identifier]
            for identifier, sub in inner.items()
        }
    assert best is not None  # noqa: S101 - type narrowing only
    layout, inner = best

    places: dict[str, Placement] = {}
    frames: list[Frame] = []
    directions: dict[str, str] = {}
    for identifier, place in layout.placements.items():
        if identifier not in inner:
            places[identifier] = place
            directions[identifier] = layout.direction
            continue
        caption = captions.get(identifier)
        top, _ = _insets(caption, theme, spacing, identifier in entered and prefer != "right")
        sub = inner[identifier]
        directions.update(sub.directions)
        # The contents are centred in whatever width the engine gave the frame,
        # which is at least what they asked for and may be more once peers are
        # normalised. Centring rather than left-aligning keeps a group of two
        # looking deliberate inside a frame stretched to match a group of four.
        dx = place.x + (place.width - sub.width) / 2
        dy = place.y + top
        for member, inside in sub.places.items():
            places[member] = replace(inside, x=inside.x + dx, y=inside.y + dy)
        frames.extend(frame.moved(dx, dy) for frame in sub.frames)
        frames.append(
            Frame(
                id=identifier,
                x=place.x,
                y=place.y,
                width=place.width,
                height=place.height,
                # Top-left, at its own width, rather than centred across the
                # frame: a caption is a label *of* the container and not a title
                # *over* its contents, and the corner is the one part of a frame
                # an arrow arriving from above never wants.
                caption=(None if caption is None else caption.moved_to(place.x, place.y)),
                depth=depth,
                region_of=nesting.parent.get(identifier, "")
                if identifier in nesting.regions
                else "",
            )
        )

    return Arrangement(
        layout=layout,
        places=places,
        frames=tuple(frames),
        directions=MappingProxyType(directions),
    )


def _shares(layout: Layout, max_width: float) -> dict[str, float]:
    """The boxes that make `layout` too wide, each with the share of its width to keep.

    Running down, a rank is a row and only the rows wider than the canvas count:
    a control plane alone in its row keeps its packing while the two nodes beside
    each other below it give way, by as much as their own row overflows. Running
    across, every rank adds to the width, so every box gives way alike.
    """
    if layout.direction != "down":
        return dict.fromkeys(layout.placements, max_width / layout.width)
    shares: dict[str, float] = {}
    for rank in layout.ranks:
        placed = [i for i in rank if i in layout.placements]
        if not placed:
            continue
        extent = max(layout.placements[i].right for i in placed) - min(
            layout.placements[i].x for i in placed
        )
        if extent > max_width:
            shares.update(dict.fromkeys(placed, max_width / extent))
    return shares


def _bar_reach(
    identifier: str,
    turning: Mapping[str, tuple[str, ...]],
    nesting: Nesting,
    here: frozenset[str],
    inner: Mapping[str, Arrangement],
    sizes: Mapping[str, tuple[float, float]],
) -> float:
    """How wide `identifier` is laid out: its own width, or for a bar whose arrows
    all reach into one group of this level, at least that group's width."""
    width = sizes[identifier][0]
    ends = turning.get(identifier)
    if not ends:
        return width
    reached = {nesting.lift(end, here) for end in ends}
    if len(reached) != 1:
        return width
    (group,) = reached
    return max(width, sizes[group][0]) if group is not None and group in inner else width


def _regions_layout(
    level: Sequence[str],
    sizes: Mapping[str, tuple[float, float]],
    spacing: Spacing,
    max_width: float,
    *,
    across: bool = True,
) -> Layout:
    """A composite state's regions: side by side when they fit across, else stacked.

    Stacked whatever the width when `across` is false: a machine reading left to
    right has its regions one over another, at right angles to its flow.

    Never a grid, which is what a layered engine makes of unconnected boxes too
    wide for one row: a divider has to run from one side of the composite to the
    other. Each region is stretched to the full height of the row, or the full
    width of the column, so it is bounded by the dividers and the frame alone.
    """
    gap = spacing.node_gap
    wide_row = sum(sizes[i][0] for i in level) + gap * (len(level) - 1)
    places: dict[str, Placement] = {}
    if across and wide_row <= max_width:
        tall = max(sizes[i][1] for i in level)
        x = 0.0
        for identifier in level:
            places[identifier] = Placement(x, 0.0, sizes[identifier][0], tall, 0)
            x += sizes[identifier][0] + gap
        return Layout(placements=places, width=wide_row, height=tall, direction="right")
    wide = max(sizes[i][0] for i in level)
    y = 0.0
    for rank, identifier in enumerate(level):
        places[identifier] = Placement(0.0, y, wide, sizes[identifier][1], rank)
        y += sizes[identifier][1] + gap
    return Layout(
        placements=places, width=wide, height=y - gap, direction="down", fits=wide <= max_width
    )


def crossed(edges: Sequence[tuple[str, str]], nesting: Nesting) -> frozenset[str]:
    """The groups some edge arrives *into* from outside.

    Entered, not merely crossed: an edge on its way out of a frame leaves from a
    box that is already inside it and needs no room at the top to do so. A frame
    nothing enters holds its contents tight under its caption, which is the
    common case and should not pay for the rare one.
    """

    def ancestors(identifier: str) -> set[str]:
        found: set[str] = set()
        current = nesting.parent.get(identifier)
        while current is not None:
            found.add(current)
            current = nesting.parent.get(current)
        return found

    boundaries: set[str] = set()
    for source, target in edges:
        boundaries |= ancestors(target) - ancestors(source)
    return frozenset(boundaries)


def _insets(
    caption: Box | None, theme: Theme, spacing: Spacing, entered: bool
) -> tuple[float, float]:
    """How much clear space a frame keeps above and below its contents.

    Below, the padding. Above, the caption — plus, for a frame something crosses
    into, a **rank gap**, which is this codebase's name for "enough room for an
    arrow to turn in". An edge arriving from outside has to get past the caption
    to reach the first box, and given only the padding the router arrives with a
    few units of straight line and refuses to draw a head on it: the right
    refusal, the wrong geometry to hand it. A frame nothing crosses does not pay
    for this, which is why a plain container is not mostly empty band. Nor does
    one in a machine arranged reading across, whose arrows come in from the side.
    """
    if caption is None:
        return theme.box.padding.top, theme.box.padding.bottom
    room = (spacing.turn_gap or spacing.rank_gap) if entered else theme.box.padding.top
    return caption.height + room, theme.box.padding.bottom


def captions_for(
    document: Document, nesting: Nesting, theme: Theme, measurer: TextMeasurer, limit: float
) -> dict[str, Box]:
    """One sized caption per group that has text. A group may be silent."""
    return {
        group.id: size_box(
            group.text,
            theme=theme,
            measurer=measurer,
            role=GROUP_ROLE,
            level=GROUP_LEVEL,
            max_width=limit,
            shape="rect",
        )
        for group in document.groups
        if group.text and group.id in nesting.groups
    }


def caption_obstacle(frame: Frame) -> tuple[Obstacle, ...]:
    """The frame's caption text, as an obstacle for routing.

    A caption sits in the top-left corner of its frame and an edge arriving
    there goes straight through it, which is the "no line crosses text" rule
    broken by the one piece of text the frame owns. The caption occupies its own
    width and no more, so the rest of the top edge stays open for anything that
    needs to come in.
    """
    caption = frame.caption
    if caption is None:
        return ()
    return (
        Obstacle(
            f"{frame.id}:caption",
            x=caption.x,
            y=caption.y,
            width=caption.width,
            height=caption.height,
        ),
    )


def frame_anchors(frames: Sequence[Frame]) -> tuple[Obstacle, ...]:
    """Each frame as a box an edge may **end on**, and only that.

    Routing keeps two questions about a box apart — *may a line cross you* and
    *may a line land on you* — and a frame answers no to the first and yes to the
    second. It has always answered no: an edge reaching a member has to cross the
    border to get there, and a frame that blocked it would make the diagram
    undrawable rather than tidy. What R5-2 added is the yes.

    An edge that names a group is the relation that belongs to the container
    rather than to any one box in it — a platform that watches the cluster, a
    report produced by the service. Drawn from a member it says something
    narrower and wrong, and picking which member is exactly the coordinate
    decision an author must not have to make.

    A rectangle with no `shape`, because a frame is drawn as one: the outline is
    a `Rect` and the border an arrow lands on is that rectangle.
    """
    return tuple(
        Obstacle(frame.id, x=frame.x, y=frame.y, width=frame.width, height=frame.height)
        for frame in frames
    )


def border_obstacles(frame: Frame, theme: Theme) -> tuple[Obstacle, ...]:
    """The four sides of a frame, as thin obstacles.

    For label placement, not for routing. A frame's *interior* must stay open —
    an edge between two boxes inside a group has to put its label in there with
    them — but its *border* must not have text sitting on it, which is the same
    rule that keeps a label off a box. Four thin rectangles say exactly that and
    nothing more.
    """
    thickness = theme.edge.clearance * 2
    half = thickness / 2
    return (
        Obstacle(
            f"{frame.id}:top", x=frame.x, y=frame.y - half, width=frame.width, height=thickness
        ),
        Obstacle(
            f"{frame.id}:bottom",
            x=frame.x,
            y=frame.bottom - half,
            width=frame.width,
            height=thickness,
        ),
        Obstacle(
            f"{frame.id}:left", x=frame.x - half, y=frame.y, width=thickness, height=frame.height
        ),
        Obstacle(
            f"{frame.id}:right",
            x=frame.right - half,
            y=frame.y,
            width=thickness,
            height=frame.height,
        ),
    )


def region_separators(
    frames: Sequence[Frame],
) -> tuple[tuple[tuple[float, float], tuple[float, float]], ...]:
    """The dashed lines between a composite state's orthogonal regions.

    Midway across the gap between one region and the next, from one side of the
    composite's frame to the other: a vertical line between regions laid side by
    side, which starts under the caption if the caption reaches that far, and a
    horizontal one between regions stacked.
    """
    return tuple(line for _, line in _composite_separators(frames))


def _composite_separators(
    frames: Sequence[Frame],
) -> tuple[tuple[str, tuple[tuple[float, float], tuple[float, float]]], ...]:
    """Each of `region_separators`' lines with the composite it divides."""
    by_id = {frame.id: frame for frame in frames}
    lines: list[tuple[str, tuple[tuple[float, float], tuple[float, float]]]] = []
    composites = sorted({frame.region_of for frame in frames if frame.region_of})
    for composite in composites:
        outer = by_id[composite]
        regions = sorted(
            (frame for frame in frames if frame.region_of == composite),
            key=lambda frame: (frame.x, frame.y),
        )
        across = all(first.right <= second.x + 0.01 for first, second in pairwise(regions))
        if not across:
            regions.sort(key=lambda frame: (frame.y, frame.x))
        for first, second in pairwise(regions):
            if across:
                x = (first.right + second.x) / 2
                caption = outer.caption
                top = (
                    caption.y + caption.height
                    if caption is not None and caption.x + caption.width > x
                    else outer.y
                )
                lines.append((composite, ((x, top), (x, outer.bottom))))
            else:
                y = (first.bottom + second.y) / 2
                lines.append((composite, ((outer.x, y), (outer.right, y))))
    return tuple(lines)


def region_dividers(frames: Sequence[Frame]) -> dict[str, tuple[tuple[str, float], ...]]:
    """Per composite with regions, where its dividers meet its border: `x` or `y`, and where.

    For routing, so no arrow to or from the composite lands where a divider does.
    """
    found: dict[str, list[tuple[str, float]]] = {}
    for composite, (start, end) in _composite_separators(frames):
        found.setdefault(composite, []).append(
            ("x", start[0]) if start[0] == end[0] else ("y", start[1])
        )
    return {composite: tuple(lines) for composite, lines in found.items()}


def separator_obstacles(
    lines: Sequence[tuple[tuple[float, float], tuple[float, float]]], theme: Theme
) -> tuple[Obstacle, ...]:
    """Each region separator as a thin obstacle, so no label sits on it."""
    half = theme.edge.clearance
    return tuple(
        Obstacle(
            f"\x00separator {index}",
            x=min(x1, x2) - half,
            y=min(y1, y2) - half,
            width=abs(x2 - x1) + half * 2,
            height=abs(y2 - y1) + half * 2,
        )
        for index, ((x1, y1), (x2, y2)) in enumerate(lines)
    )


def frame_primitives(frame: Frame, theme: Theme, measurer: TextMeasurer) -> tuple[Primitive, ...]:
    """The frame's outline, then its caption across the top of it.

    A composite state's region draws nothing: it is part of its composite's
    frame, and `region_separators` draws what divides it from the next.
    """
    if frame.region_of:
        return ()
    tone = theme.frames.tone_at(frame.depth)
    rect = Rect(GROUP_ROLE, x=frame.x, y=frame.y, width=frame.width, height=frame.height)
    if tone:
        # Washed, not coloured: the page's ink at part opacity, laid over any
        # parent frame's wash, so nesting reads a step darker per level.
        rect = replace(rect, fill="solid", fill_colour="currentColor", fill_opacity=tone)
    outline: tuple[Primitive, ...] = (rect,)
    if frame.caption is None:
        return outline
    return (*outline, *text_runs(frame.caption, theme, measurer))


__all__ = [
    "GROUP_LEVEL",
    "GROUP_ROLE",
    "Arrangement",
    "Frame",
    "Nesting",
    "arrange",
    "border_obstacles",
    "caption_obstacle",
    "captions_for",
    "frame_anchors",
    "frame_primitives",
    "nesting_of",
    "region_dividers",
    "region_separators",
    "separator_obstacles",
]
