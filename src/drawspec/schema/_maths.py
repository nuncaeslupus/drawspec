"""What a document of one of the eight maths kinds says, parsed.

`waves`, `distribution`, `vertices`, `contour`, `array`, `transform`, `mesh` and `walk`
each keep their whole payload in one value on the `Document`, so a kind is one field
there rather than a dozen. Nothing here is a position: the numbers are the mathematics
(a mean, a matrix, a learning rate), and the drawing is computed from them.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Wave:
    """One lane of a `waves` drawing."""

    id: str = ""
    text: str = ""
    shape: str = "sine"
    cycles: float = 1.0
    amplitude: float = 1.0
    phase: float = 0.0
    stretch: float = 1.0
    at: float = 0.5
    of: tuple[int, ...] = ()
    """For a `sum`: the lanes it adds up, by index."""


@dataclass(frozen=True)
class Waves:
    waves: tuple[Wave, ...]
    relation: str = ""


@dataclass(frozen=True)
class Density:
    """One curve of a `distribution`."""

    id: str = ""
    text: str = ""
    shape: str = "normal"
    mean: float = 0.0
    sd: float = 1.0
    low: float = 0.0
    high: float = 1.0
    a: float = 1.0
    b: float = 1.0


@dataclass(frozen=True)
class DensityRegion:
    """A shaded stretch under one curve; an end that is None runs to the curve's own."""

    of: int
    low: float | None = None
    high: float | None = None
    text: str = ""
    id: str = ""


@dataclass(frozen=True)
class DensityMark:
    at: float
    text: str = ""
    id: str = ""


@dataclass(frozen=True)
class Distribution:
    curves: tuple[Density, ...]
    regions: tuple[DensityRegion, ...] = ()
    marks: tuple[DensityMark, ...] = ()
    label: str = ""
    low: float | None = None
    high: float | None = None


@dataclass(frozen=True)
class Vertex:
    id: str
    text: str = ""
    group: str = ""


@dataclass(frozen=True)
class VertexEdge:
    source: str
    target: str
    weight: float | None = None
    strong: bool = False
    id: str = ""


@dataclass(frozen=True)
class Vertices:
    vertices: tuple[Vertex, ...]
    edges: tuple[VertexEdge, ...] = ()
    directed: bool = False
    layout: str = "auto"
    shortest: tuple[str, str] | None = None


@dataclass(frozen=True)
class Descent:
    """One path down a `contour`'s surface."""

    start: str
    id: str = ""
    text: str = ""
    rate: float = 0.3
    momentum: float = 0.0
    steps: int = 12


@dataclass(frozen=True)
class Contour:
    surface: str = "bowl"
    stretch: float = 2.0
    tilt: float = 20.0
    levels: int = 7
    paths: tuple[Descent, ...] = ()
    minimum: str = ""
    across: str = ""
    up: str = ""


@dataclass(frozen=True)
class ArrayMark:
    at: int
    to: int
    text: str = ""
    role: str = "point"
    id: str = ""


@dataclass(frozen=True)
class ArrayRow:
    cells: tuple[str, ...]
    id: str = ""
    text: str = ""
    then: str = ""
    marks: tuple[ArrayMark, ...] = ()


@dataclass(frozen=True)
class Array:
    rows: tuple[ArrayRow, ...]
    direction: str = "down"
    indices: bool = False
    arrows: bool = True


@dataclass(frozen=True)
class Transform:
    matrix: tuple[tuple[float, float], tuple[float, float]]
    shape: str = "circle"
    style: str = "map"
    name: str = "A"
    labels: bool = True


@dataclass(frozen=True)
class Mesh:
    outline: str = "beam"
    columns: int = 8
    rows: int = 4
    elements: str = "triangles"
    taper: float = 1.0
    along: tuple[float, ...] = ()
    across: tuple[float, ...] = ()
    fixed: str = "none"
    load: str = "none"
    load_text: str = ""
    low: str = ""
    high: str = ""


@dataclass(frozen=True)
class WalkPath:
    id: str = ""
    text: str = ""


@dataclass(frozen=True)
class Walk:
    paths: tuple[WalkPath, ...]
    model: str = "brownian"
    start: float = 0.0
    drift: float = 0.0
    volatility: float = 1.0
    steps: int = 120
    seed: int = 1
    mean: str | None = None
    spread: bool = False
    across: str = ""
    up: str = ""
