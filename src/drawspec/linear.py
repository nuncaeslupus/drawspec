"""The singular value decomposition of a map of the plane, in closed form."""

from __future__ import annotations

import math
from dataclasses import dataclass

Pair = tuple[float, float]
Matrix = tuple[Pair, Pair]


@dataclass(frozen=True)
class Decomposition:
    """`A = U S V^T`: turn by `V^T`, stretch along the axes by `stretch`, turn by `U`."""

    u: Matrix
    stretch: Pair
    v: Matrix
    """Its columns are the directions that stay at right angles."""


def times(first: Matrix, second: Matrix) -> Matrix:
    (a, b), (c, d) = first
    (e, f), (g, h) = second
    return ((a * e + b * g, a * f + b * h), (c * e + d * g, c * f + d * h))


def apply(matrix: Matrix, point: Pair) -> Pair:
    (a, b), (c, d) = matrix
    return (a * point[0] + b * point[1], c * point[0] + d * point[1])


def transposed(matrix: Matrix) -> Matrix:
    (a, b), (c, d) = matrix
    return ((a, c), (b, d))


def svd(matrix: Matrix) -> Decomposition:
    """Decompose `matrix`; the larger stretch first, neither negative.

    `V` is always a turn, and the first direction points right (or straight up), so a
    drawing does not flip when the numbers change a little. A mirror image is in `U`.
    """
    (a, b), (c, d) = matrix
    angle = math.atan2(2 * (a * b + c * d), a * a + c * c - b * b - d * d) / 2
    v: Matrix = ((math.cos(angle), -math.sin(angle)), (math.sin(angle), math.cos(angle)))
    first, second = transposed(times(matrix, v))
    large, small = math.hypot(*first), math.hypot(*second)
    if large < 1e-12:
        return Decomposition(((1.0, 0.0), (0.0, 1.0)), (0.0, 0.0), v)
    across = (first[0] / large, first[1] / large)
    turned = (-across[1], across[0])
    if turned[0] * second[0] + turned[1] * second[1] < 0:
        turned = (across[1], -across[0])
    if small < 1e-9 * large:
        small = 0.0
    return Decomposition(transposed((across, turned)), (large, small), v)
