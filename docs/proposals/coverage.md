# `coverage`: equal circles on a lattice with a declared overlap

Issue #140. A `venn` says what overlaps, not how much, and refuses a size on
purpose. Some figures are about *how much*: Wi-Fi coverage cells, where each
access point's circle overlaps its neighbours by a stated share.

## The original

The opos `tic/redes-wifi` figure: four cells on a triangular lattice, only
neighbours overlapping, labelled "solapament 15-20 %". It was hand-drawn, and
once showed 7.7 % under a label that said 15-20 %. Opened: the issue text and
the figure's description. Not opened: other published Wi-Fi site-survey figures.

## What it draws

- `layout` `hex` (default), `row` or `square`; `overlap` a fraction of the
  diameter; 2 to 8 `cells` (`id`, `text`, `role`); `centre_marks`; `note`.
- Centre distance `2r(1 - overlap)`, asserted on the rendered SVG.

## What it refuses

- `overlap` of 0 or less, or 1 or more.
- An overlap at which cells that are not neighbours would touch: the nearest
  such pair is `m` steps apart (sqrt(3) on `hex`, sqrt(2) on `square`, 2 in a
  `row`), so the limit is `1 - 1/m` (0.4226, 0.2929, 0.5). Computed from the
  cells given: two or three hex cells have no such pair.
- More than eight cells, by the readability budget.
- `overlap_of: area` (not supported yet), `radius`, `edges`, `sets`.

## Questions for the owner

- An overlap by area (`overlap_of: "area"`), solved for the circles, if a figure needs it.
- Whether `note` should instead reuse the top-level `caption`.
