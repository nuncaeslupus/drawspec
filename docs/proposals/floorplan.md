# Proposal: `floorplan`: a house's rooms, with no coordinates

Status: **built**. Owner request (2026-12-27): "a house with some rooms and usual
elements. But how to do it without coordinates? By approximate or percentage room size
and position respect to other rooms?" Size **L**: the drawing is simple, the work is in
turning an arrangement into a plan and furnishing it.

drawspec used to turn floor plans away, because their point is where things are. For a
house that is only half true: nobody describes one by coordinates. They say what is
beside what, and roughly how big.

## The originals

Opened:

* [MeltFlex, floor plan examples with dimensions](https://www.meltflexai.com/blog/floor-plan-examples-with-dimensions):
  thirteen plans, from a 50 m² flat to a five-bedroom house. Three to twelve spaces each;
  bedrooms of 10 to 19 m², bathrooms of 4 to 6, living rooms of 25. Names in the rooms,
  often with the area under them. Porches and decks beside the house, not in its area.
* [RoomSketcher, floor plan symbols](https://www.roomsketcher.com/blog/floor-plan-symbols/):
  the vocabulary. A door is its leaf and the arc it sweeps, a sliding door two overlapping
  lines, an opening a gap, a window a thin rectangle with a line down the middle, stairs
  parallel treads with an arrow up, a bed its pillows (one or two).
* [Schematex, two-bed apartment](https://schematex.js.org/examples/floorplan-two-bed-apartment):
  the nearest thing written as text. Rooms are chained (`right-of`, `below`) from one at
  `0,0`, each with its measured width and depth; doors go `between` two rooms, as here.
  Its page describes the source and does not show it.

Seen only as search results: Sweet Home 3D's, Planner 5D's and Cedreo's symbol guides.

## Ways to say where a room is

| | How it reads | Why, or why not |
|---|---|---|
| Relative | `kitchen right-of living`, with a width and a depth each | Close to speech, but sizes that do not add up leave gaps or overlaps, and the author does the arithmetic to avoid them |
| A character grid | `LLK / LLB / HHB`, with column widths | L-shapes come free, but walls that do not line up need a column for every cut: coordinates by another name |
| **Rows and areas** (chosen) | `"living kitchen"`, `"hall"`, `"bed (bath / wc)"`, each room about so many m² | Reads as the plan lies. The areas settle every width and depth, so there is never a gap, and nothing to add up |

An area is also the number people know: a flat is sold by it.

## Decisions

* **A room named twice is one room**, which gives L-shapes; an `open` door takes the wall
  away between two rooms, which gives open plans.
* **Walls within 35 cm of lining up are lined up.** Sizes are approximate, and a small
  step reads as a mistake.
* **The house's proportions are chosen** when `across` is not given: the ones that leave
  the rooms least narrow.
* **A door is on the wall its two rooms share.** By default it is hinged at a corner and
  opens into its `to` room, away from other doors.
* **Furniture is a list of names.** Each piece has real sizes (a double bed is 1.6 by
  2.0 m, or 1.4 by 1.9 when that will not fit) and finds a place against a wall, clear of
  the doors and of the room's name. Tall pieces avoid windows, a television faces the
  sofa, a fridge goes beside the counter. A side after the name overrules the place.
* **Sides are the page's** (`top`, `left`), not the compass's: the author looks at the
  page. `north` draws an arrow.
* **Items**: each room and each door has its own `data-id` group; walls and windows are
  the shell and carry nothing. A tool that reveals the plan step by step (reelspec) shows
  the empty house, then its rooms, then its doors.

## What it refuses

At the pointer, with the reason: coordinates and sizes in place of an `area`; a door
between rooms that do not touch, or on a wall too short for it; a window on an inside
wall; a room under 0.8 m across; a piece it does not know or that has nowhere to stand;
parts of a room that do not touch; more than 16 rooms, 24 doors, 8 pieces to a room.

Not drawn: **measured lines**, which would claim a precision the areas do not have;
**several floors**, one drawing each; sloping and curved walls; plumbing and wiring.

## Left for later

* A text form (rooms as character boxes).
* `link` on a room.
* Furniture of the author's own, with a size and a name.
