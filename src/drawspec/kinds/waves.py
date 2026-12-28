"""The `waves` kind: waves one above another over the same stretch of time.

The Fourier figure (a signal and the sines it is made of) and the wavelet figure (one
ripple at three scales). A lane is computed from its shape and its cycles, never from
data; **every lane is drawn at one scale**, so a harmonic a third as tall looks it; and a
`sum` is really the sum of the others, so the picture cannot disagree with itself.

When the sum is the first wave, an arrow runs from it down to its parts, taken apart;
when it is the last, from the parts into it, put together.

Each wave is an item with its name and its baseline, in the order written, so a figure
that is revealed piece by piece shows the signal, then each part.
"""

from __future__ import annotations

import math
from typing import Final

from drawspec.kinds.plotting import Page, Point, rounded
from drawspec.scene import Item, Path, Scene
from drawspec.schema import Document
from drawspec.schema._maths import Wave
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme

#: Lengths in units, a unit being the body size over eleven.
SWING: Final = 26.0
"""Half the height of the tallest wave."""

FLOOR: Final = 9.0
"""The least half-height a lane is given, so a faint harmonic keeps its own row."""

LANE_GAP: Final = 14.0
NAME_GAP: Final = 12.0
ARROW: Final = 30.0
"""How long the arrow between a sum and its parts is."""

#: The most of the width the names may take.
NAME_SHARE: Final = 0.28

#: Straight pieces per cycle of the fastest wave, and the least across a drawing.
PIECES: Final = 32
PIECES_MIN: Final = 240
PIECES_MAX: Final = 1280

#: A wavelet's half-width at stretch 1, as a share of the drawing, and its ripples in it.
WAVELET_WIDTH: Final = 0.13
WAVELET_RIPPLE: Final = 5.0


def height_at(wave: Wave, t: float, every: tuple[Wave, ...]) -> float:
    """How high `wave` stands at `t`, a share of the drawing from 0 to 1."""
    if wave.shape == "sum":
        return sum(height_at(every[index], t, every) for index in wave.of)
    if wave.shape == "wavelet":
        z = (t - wave.at) / (WAVELET_WIDTH * wave.stretch)
        return wave.amplitude * math.cos(WAVELET_RIPPLE * z) * math.exp(-z * z / 2)
    turn = (wave.cycles * t + wave.phase / 360) % 1.0
    if wave.shape == "sine":
        return wave.amplitude * math.sin(2 * math.pi * turn)
    if wave.shape == "square":
        return wave.amplitude * (1.0 if turn < 0.5 else -1.0)
    if wave.shape == "sawtooth":
        return wave.amplitude * (2 * turn if turn < 0.5 else 2 * turn - 2)
    return wave.amplitude * (1 - 4 * abs((turn + 0.25) % 1.0 - 0.5))


def _jumps(wave: Wave, every: tuple[Wave, ...]) -> set[float]:
    """Where `wave` leaps from one level to another."""
    if wave.shape == "sum":
        return {t for index in wave.of for t in _jumps(every[index], every)}
    if wave.shape not in ("square", "sawtooth"):
        return set()
    half = 0.5 if wave.shape == "square" else 1.0
    first = 0.0 if wave.shape == "square" else 0.5
    found = set()
    start = math.floor(wave.phase / 360) - 1
    for k in range(int((wave.cycles + 3) / half) + 1):
        t = (start + first + k * half - wave.phase / 360) / wave.cycles
        if 1e-6 < t < 1 - 1e-6:
            found.add(t)
    return found


def samples(wave: Wave, every: tuple[Wave, ...]) -> list[Point]:
    """The wave as (share of the width, height), with both sides of every leap."""
    parts = [every[index] for index in wave.of] if wave.shape == "sum" else [wave]
    fastest = max(
        WAVELET_RIPPLE / (2 * math.pi * WAVELET_WIDTH * part.stretch)
        if part.shape == "wavelet"
        else part.cycles
        for part in parts
    )
    count = min(PIECES_MAX, max(PIECES_MIN, math.ceil(PIECES * fastest)))
    # A square wave needs only its corners, and drawing no more keeps them sharp.
    times = {0.0, 1.0} if wave.shape == "square" else {i / count for i in range(count + 1)}
    for t in _jumps(wave, every):
        times |= {t - 1e-7, t + 1e-7}
    # The ends are read just inside: a whole number of cycles ends where it began.
    return [(t, height_at(wave, min(max(t, 1e-7), 1 - 1e-7), every)) for t in sorted(times)]


def waves_scene(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Draw `document` as lanes of waves."""
    assert document.waves is not None  # noqa: S101 - type narrowing only
    every = document.waves.waves
    page = Page(document, theme, measurer)
    unit = page.unit
    names = [page.block(w.text, page.width * NAME_SHARE, "body") if w.text else None for w in every]
    gutter = max((name.width for name in names if name), default=0.0)
    left = gutter + NAME_GAP * unit if gutter else 0.0
    span = page.width - left
    curves = [samples(wave, every) for wave in every]
    tallest = max(abs(y) for curve in curves for _, y in curve) or 1.0
    scale = SWING * unit / tallest

    last = len(every) - 1
    down = every[0].shape == "sum" and last > 0
    into = not down and every[last].shape == "sum" and last > 0
    top = 0.0
    for index, (wave, curve, name) in enumerate(zip(every, curves, names, strict=True)):
        reach = max(FLOOR * unit, max(abs(y) for _, y in curve) * scale)
        room = max(2 * reach, name.height if name else 0.0)
        if into and index == last:
            top = _relation(page, left + span / 2, top - LANE_GAP * unit, document.waves.relation)
        middle = top + room / 2
        item = Item.entry("wave", wave.id or index)
        page.add(Path("link", points=rounded([(left, middle), (left + span, middle)])), item=item)
        role = "strong" if wave.shape == "sum" and last else "flow"
        points = rounded((left + t * span, middle - y * scale) for t, y in curve)
        page.add(Path(role, points=points), item=item)
        if name:
            page.write(name, gutter, middle, across="end", level="body", item=item)
        top += room + LANE_GAP * unit
        if down and index == 0:
            top = _relation(page, left + span / 2, top - LANE_GAP * unit, document.waves.relation)
    return page.scene()


def _relation(page: Page, x: float, top: float, words: str) -> float:
    """The arrow between a sum and its parts, from `top`; returns where the next lane starts."""
    gap = LANE_GAP * page.unit / 2
    end = top + gap + ARROW * page.unit
    item = Item.entry("relation", "relation") if words else Item.entry("relation", 0)
    page.arrow([(x, top + gap), (x, end)], item=item)
    if words:
        side = x + NAME_GAP * page.unit
        page.write(words, side, (top + gap + end) / 2, across="start", level="body", item=item)
    return end + gap
