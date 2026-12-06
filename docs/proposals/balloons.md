# Proposal: `balloons`: comic balloons with tails, for dialogues and callouts

Status: **built** (see *As built* at the end); owner answers folded in 2026-12-06. Owner request (2026-12-06). Size **S**,
close to **M**: the placement is arithmetic, the work is in the outlines and the tails.

The rules are from Nate Piekos (Blambot), *Comic Book Grammar & Tradition*
(<https://blambot.com/pages/comic-book-grammar-tradition>), cited below as **[CBG]**.
His *Better Letterer* infographics (<https://blambot.com/pages/lettering-tips>) are
images that could not be read from here, so nothing below rests on them **(check)**.

## Is it worth it?

Yes, as a small kind with a hard edge on what it draws. drawspec does not draw people,
so a speaker is only a name on the base line, the point a tail aims at (or, optionally,
the stick figure `sequence` and `usecase` already draw, for a simple strip). With that,
the shape carries information a box cannot:

* **Who says what, and how.** Speech, thought, whisper, shout and a voice from a device
  are told apart by the outline alone [CBG]. A dialogue in course notes (a language
  lesson ordering a coffee), a UX "says / thinks" pair, an incident told as who paged whom.
* **A callout with a voice.** One balloon on a slide or in a README: *"Don't push to
  main!"*, a caption box over it. Today that is a `text` block or a screenshot.
* **Teaching lettering itself.** A sheet of every balloon type side by side, with its name
  as a caption, is the figure a lettering tutorial needs.
* **A script as text.** The text form is the dialogue in comic-script layout
  (`1. ANA: …`), which is also how a writer hands it to a letterer.

What it is not: a comic page. No artwork, no panels with drawings, no sound effects
(they are never in balloons [CBG]) and no lettering craft: one font from the theme,
with the basic styling other kinds have (bold, italic, code, three sizes, capitals),
wrapped to fit the shape. Fonts, the crossbar *I*, letter spacing and the like stay out. A strip of panels is a possible later step (see *Later*).

## Use cases

### 1. A dialogue in a language lesson

```json
{
  "version": 1,
  "kind": "balloons",
  "title": "En la cafetería",
  "speakers": [{"id": "ana", "name": "Ana"}, {"id": "cam", "name": "Camarero"}],
  "balloons": [
    {"by": "cam", "text": "¡Buenos días! ¿Qué le pongo?"},
    {"by": "ana", "text": "Un café con leche, por favor."},
    {"by": "ana", "text": "Y una tostada.", "joined": true},
    {"by": "cam", "type": "whisper", "text": "Se acabó el pan…"}
  ]
}
```

Two speaker names on the base line; four balloons in reading order, each above its
speaker, the third joined to the second by a short neck (same speaker, one beat later
[CBG]), the last dashed.

### 2. Says and thinks (UX research)

One speaker, a `speech` and a `thought` balloon: the thought with its trail of three
shrinking circles toward the head, not the mouth [CBG].

### 3. Who paged whom

`{"by": "pager", "type": "radio", "text": "SEV-1: checkout down"}`: a spiky outline with
a lightning tail [CBG]; then `{"type": "shout", "by": "lead"}` and a `caption`
*"03:12, Saturday"* in the top-left corner.

### 4. A voice from off the panel

`{"from": "right", "text": "Is anybody there?"}`: no speaker; the tail runs to the right
edge and stops at the frame [CBG].

### 5. A lettering reference sheet

No `speakers`; eight balloons with `"tail": "none"` and a `label` under each (*speech*,
*thought*, *whisper*, …), in a grid.

## Balloon types (`type`)

| `type` | Outline | Tail | From |
|---|---|---|---|
| `speech` (default) | smooth, the document's `roundness` | a tapering wedge to the mouth | [CBG] |
| `thought` | a cloud: many small arcs on the same shape, so it keeps its ellipse | three or more circles shrinking toward the head | [CBG] |
| `whisper` | dashed stroke | dashed wedge | [CBG] |
| `shout` | a burst: a regular ring of sharp spikes, heavier stroke, one gap | one more, longer spike of the ring, in its heavy outline | [CBG] |
| `radio` | uniform zigzag (a device, a phone, a broadcast) | a plain lightning bolt, one zigzag | [CBG] |
| `weak` | wavy (distress, fading) | a thin wedge, its edges with one gentle wave | [CBG] |
| `caption` | a rectangle, square corners | none; placed in a corner of the frame | [CBG] |

Type defaults for the text, as the conventions go [CBG]: `thought`, `radio` and `caption`
are set in italic, `shout` in bold; a span in the text can still mark a word.

Left out: monster balloons (rough outline plus a distorted font: the font is the point),
the *squink* (an off-camera speaker marked by a little burst at the tail's end), butting
a balloon against a panel border (no panels). Each can come later on request.

## Fields

| Field | Where | Required | Decision |
|---|---|---|---|
| `speakers` | root | no | 0–6: `id`, `name`. Drawn as the name alone on the base line, left to right in the order given; the tail aims just above it. |
| `figures` | root | no | `true`: each speaker is drawn as the stick figure of `sequence`/`usecase`, its name under it, for a simple comic. Default `false`. |
| `frame` | root | no | `true`: a panel border round the drawing. On by itself when a balloon is `butted`. |
| `balloons` | root | **yes** | 1–12, in reading order. |
| `style` | root | no | `oval` (default: American, ellipse-like) or `tintin` (Hergé's *ligne claire*: near-rectangles with notched corners, thin `bolt` tails, capitals, captions butted into the top corner). A preset for `roundness`, `corners`, `case`, the tail and caption placement. |
| `corners` | root | no | `round` (default: an oval, or a rounded square by `roundness`) `notched` (Hergé's near-rectangle with a small concave notch cut from each corner) or `square` (a plain rectangle); `roundness` does not apply to the last two. For speech, whisper and caption; other types keep their outlines. Default `notched` under `tintin`. |
| `trail` | root | no | `apart` (default: a small gap between a thought's three circles) or `touching` (each touches the next). One per document. |
| `roundness` | root | no | 0–1. 1 is an ellipse, 0 a rectangle with small corners; between is a rounded square or superellipse (the "TV-shaped" balloon). One per document, as lettering stays consistent through a book [CBG]. |
| `case` | root | no | `as-written` (default; `upper` under `tintin`) or `upper`: all capitals, the comic convention and Tintin's [CBG]. Code spans keep their case. |
| `padding` | root | no | `tight`, `normal` (default) or `loose`: the room between the text and the outline, the same on every side. |
| `balloon.text` | balloon | **yes** | Up to 40 words. Wrapped so the lines fill the shape: shorter at the top and bottom of an oval. Carries the inline spans other kinds accept, `code` and **bold** (stress on a word [CBG]), plus *italic* (`*word*`), new here. A newline breaks the line. |
| `balloon.size` | balloon | no | `small`, `normal` (default) or `large`: the text size for the whole balloon. A small whisper in a big balloon, a large shout [CBG]. |
| `balloon.by` | balloon | no | A speaker `id`: the tail points at that speaker. |
| `balloon.from` | balloon | no | `left`, `right` or `top`: an off-panel voice; the tail stops at that edge. Not with `by`. |
| `balloon.type` | balloon | no | See the table above. |
| `balloon.aspect` | balloon | no | `wide`, `round` or `tall`; default `wide` (balloons are wider than tall). Sets the wrap width, so the outline follows. |
| `balloon.tail` | balloon | no | `curved` (default: a thin comma bent toward the speaker), `straight` (a thin wedge), `snake` (Hergé's thin tail: it leaves heading toward the speaker, jogs sideways once and resumes, ending in a shorter stroke, drawn as a smooth S), `bolt` (the same three fragments with angular joints, each fragment slightly curved the same way so the whole follows one gentle arc; the default under `tintin`) or `none`. A tail leaves the side of the balloon away from its speaker and crosses diagonally toward them. A `shout`'s is one plain wedge whichever of the three is said. A `thought` balloon gets its circles unless `tail` is `none`; a `caption` never has a tail. A `radio` or `weak` balloon refuses `curved`, `snake` and `bolt`. |
| `balloon.joined` | balloon | no | `true`: joined to the previous balloon, which must have the same `by`, by a short neck; only the first of the pair gets a tail. |
| `balloon.butted` | balloon | no | `top`, `left`, `right` or `bottom`: the balloon is cut flat on that side and set against the frame, to save room [CBG]. A `caption` is butted `top` by default under `tintin`. Not with `from` on the same side (the tail would run along the border). |
| `balloon.label` | balloon | no | A note under the balloon, outside it (use case 5). Not on a caption. |

## Rules the layout follows

* **Reading order is the order written**: left to right, then top to bottom. Each balloon
  sits in its speaker's column, one row lower than the balloon before it, so a reader
  meets them in sequence and no two tails cross.
* **Tails point at the speaker and stop short**: at about half to three fifths of the way
  from the balloon to the head [CBG], tapering to a point; a `thought` trail aims at the
  head itself.
* **No tangents**: a balloon either overlaps nothing or clears it by a gap; nothing just
  touches [CBG].
* **The text decides the size**: the wrap width comes from `aspect` and the word count;
  the outline is the text block grown by `padding` and fitted with the chosen shape.
* **Captions go in the top-left corner** (the first thing read), stacked if several.
* **A butted balloon** keeps its shape on three sides and is cut by a straight line on
  the fourth, which lies on the frame's inner edge; its text wraps to the cut shape.

## Refused, and why

| Refused | Why |
|---|---|
| `font`, a size in points, letter spacing, underline, colour per word, the crossbar *I* rule | Lettering craft is out of scope (owner decision); one font from the theme and three sizes. |
| `x`, `y`, `width`, a tail `angle` | Placement and tails follow from the order and the speaker. |
| `roundness` or `corners` on a balloon | One balloon shape per document [CBG]. |
| `by` and `from` together; `by` naming no speaker | A tail has one end. |
| `joined` on the first balloon or across speakers | A neck joins one speaker's beats. |
| A tail on a `caption`; `curved`, `snake` or `bolt` on a `thought` | A caption is a narrator; a thought trail is circles. |
| More than 40 words in a balloon, 12 balloons, 6 speakers | Readability budget: a balloon past that is a paragraph. |
| Sound effects, `sfx` | They are never in balloons [CBG]. |
| `edges` | A balloon is related to a speaker by its tail. |
| Breaking the frame (the gutter showing through a butted balloon) | A page-design choice, with no panels to design [CBG]. |

## Output

* **SVG**: the theme's paper colour fills balloons, the ink colour strokes them; new
  theme keys `[balloons] stroke` (width) and `shout-stroke`. Each balloon and speaker is
  an interactive item; a speaker's neighbours are its balloons.
* **Text form**: the script, one numbered line per balloon,
  `2. ANA (whisper): Un café con leche, por favor.`, captions as `CAPTION:`,
  off-panel voices as `ANA (off):`.

## Later, not in this proposal

* `panels`: a strip of two to four frames, the balloons split among them.
* A balloon as a callout on other kinds (a `note` drawn as a balloon pointing at a node).

## Decisions for the owner

Decided 2026-12-06: speakers are names, with stick figures optional (`figures`); the
Tintin style is `style: tintin`; balloons can butt against the frame (`butted`); the
seven types above, monster and squink skipped for now. Basic styling is in (bold, italic, code, `size`, `case`); lettering craft is not. No questions remain open.

## As built

Built as proposed, as its own kind (`kinds/balloons.py`), with a text form. What the
proposal left open, and what was settled while building:

* **The tail is on the last of a joined chain, not the first.** A tail from the first
  balloon of a stacked pair would run through the second; the neck joins the beats and
  the lowest balloon, nearest the speaker, carries the tail. The chain is one outline.
* **A tail is thin where it meets the balloon, never wide** (the owner's reading of
  Hergé's panels). Its base is a tenth of the balloon's width, kept between 0.4 and 0.9
  type sizes (6 to 14 px at the normal size), and it tapers to a point. It is 0.4 to 0.85
  balloon heights long (0.95 at most for `tintin`), aimed at the speaker, and stops at 55 %
  of the way there when that is within those bounds, so it is never a needle nor a stub.
  An off-panel voice's tail points at the frame but does not reach it. `curved` (the
  default) is a comma, both edges bent the same way, bowed away from the side it travels
  to so that it leaves steeply and hooks toward the speaker; `straight` is a thin wedge;
  `snake` is Hergé's bolt, a thin tail that leaves already heading toward the speaker, runs
  about half its length, jogs sideways and resumes toward them, narrowing to a point. `bolt` is the same three strokes with angular joints, each stroke slightly curved; `tintin` defaults to `bolt` (`snake` stays available). A `radio` or `weak`
  balloon draws its own tail (a plain bolt, a gently waved wedge) when `tail` is left out;
  `curved`, `snake` and `bolt` are refused there, and `straight` gives a plain wedge; a `shout` always has a plain wedge, part of its one heavy outline.
* **Corners.** `round` is the superellipse (or, under `tintin` with `corners: round`, a
  rounded rectangle); `square` is a plain rectangle fitted to the text (`roundness` plays
  no part); `notched` is a rectangle fitted to the text with a quarter-circle
  notch about each corner, 0.3 body-text sizes in radius (at most 30 % of the half height),
  the same on every balloon of the drawing (absolute, from the body size, not from each
  balloon's own size), so the outline turns in and out again as in the panels. `roundness` plays no part in a
  notched balloon. A caption butted into the frame keeps the corners on the frame square.
  A `thought`, `shout`, `radio` and `weak` balloon keep their own outlines.
* **Tails are diagonal, after Hergé.** With the speaker to one side of the balloon's centre
  the tail leaves the bottom edge on the other side (half its half width off the centre)
  and crosses toward the speaker, 38 to 60 degrees off the vertical (aimed at the speaker
  when that falls within, else held to the nearer limit). Balloons lean toward the middle
  of the page, a lone speaker's alternately, by the distance that makes the angle about 45
  degrees (up to 17 % of the page), so the tail is clearly diagonal; the sideways search for
  a free place starts from there. A voice from a side or the top leaves straight toward it.
* **A `bolt` is the same bolt with angular joints** (`bolt_fragments`): the corners of
  `snake_spine` (bends pushed out 1.7 times, as for `snake`), but each of the three fragments
  a quadratic curve bowed off its chord by 2 % (+/-0.5, seeded by the balloon) of its length,
  all the same way round, so the two joints stay angles (35 to 150 degrees of turn) while no
  fragment turns more than 20 degrees; the outline is the plain mitred bolt, 0.85 of the base's
  half width tapering to the point. `tintin` defaults to it.
* **A `snake` is one purposeful bolt** (`snake_spine`): a straight run of 49 % (+/-3) of its
  length, a jog of 8 % (+/-1) at 80 (+/-10) degrees to the way it was going, then the
  rest toward the speaker; the first and last strokes lean equally to the side the jog
  leaves, so both head within 20 degrees of the speaker, and the last is made shorter than
  the first. The variation is an LCG seeded by the balloon's index. It narrows linearly
  from 0.85 of the base's half width to the point. A `snake` is drawn smooth: its bends are
  pushed out 1.7 times from the chord and rounded (quadratic curves through the middles of
  the strokes) into one S, the width held under 0.7 of the local radius of curvature and
  averaged so the inner edge never folds; no interior corner turns more than 30 degrees. A
  `radio`'s tail stays the angular bolt, without the variation (49 %, 8 %, 80 degrees,
  corners mitred). A `weak`'s is a thin wedge bowed 0.1 of its length whose two edges carry,
  in step, the weak outline's kind of wobble: waves 1.7 type sizes long and 0.17 type sizes
  high (several small waves, tapering). A `shout`'s tail is part of its one heavy outline:
  it is one more spike of the ring, a longer one, standing in place of the spike whose outward
  direction is nearest the speaker (leaning at most 24 degrees off it): its base runs from the
  valley before that spike to the valley after, one spike base wide like the others, so the
  ring's rhythm is unbroken, and ring and tail are one polygon in one stroke weight.
* **A `tintin` bolt follows Hergé's measured proportions.** Measured from Hergé panels supplied
  by the owner (7 tails, 16 corners, in the cap height of each panel's lettering; capital 24 to
  65 px):

  | | measured | used |
  |---|---|---|
  | corner (rounding or notch), along the edge | 0.10 to 0.4 cap, median 0.2 (a small stepped nick, never large) | 0.3 body-text sizes, every balloon alike (0.15 looked too small to the owner) |
  | tail base width | 0.3 to 0.55 cap | 0.42 type sizes (0.85 of it at the outline) |
  | tail length | 2.7 to 4.5 cap, 0.65 to 1.25 balloon heights | 0.8 of an ordinary tail |
  | first fragment / jog / last fragment | 0.13 to 0.4, 0.10 to 0.15, 0.5 to 0.75 of the length | 0.25, 0.12, 0.63 (varying a little) |
  | jog angle | 60 to 80 degrees to the tail's direction | 70 |
  | edges | parallel through the first fragment and the jog, both kinked at the jog, then taper to a sharp point | held to the jog, then tapering |
  | curvature | 0 to 2 % of a fragment, same way | 2 % (`BOLT_CURVE`) |

* **The outlines' irregularity is deterministic.** A small integer LCG seeded by the
  balloon's index drives it (no `random`, no `hash()`), with the rounded `_sin`/`_cos`
  helpers for all trigonometry, so CPython and Pyodide agree. A `thought` is a cloud: 14 to 24
  round bumps (about one for every 2.4 type sizes of the text shape's perimeter) centred
  ON the text's shape and evenly spaced, 1.3 radii apart, their radii within 18 % of the
  mean, each overlapping its neighbours, the outline the outer contour of the union, so
  the cloud keeps a clear elliptical silhouette; its trail is three shrinking circles on a
  gentle diagonal arc toward the speaker, the first the widest and grown out of the cloud's
  edge as part of its outline; `trail: apart` leaves 0.45 of the smaller circle's radius
  between them, `touching` none. A `shout` is a regular ring of 16 to 28 sharp spikes (one
  for every 1.9 type sizes of perimeter, 1.5 type sizes tall, varying by up to 25 %) round
  the text's shape, each tip on a ray from its centre (the rays run parallel along the
  middle of a wide ellipse and fan out at its ends), the tail replacing the valley between
  two of them; a `radio`
  is a zigzag whose teeth divide the perimeter evenly, pointing radially; a `weak` outline
  is one even wave of about nine type sizes' wavelength (as first built).
* **Balloons are slid sideways to keep tails apart.** Each is first put in its speaker's
  column, and moved the least that clears every earlier tail (and its own tail clears the
  balloons above it). If no place is free the drawing is a `FitError`.
* **No speakers means a grid.** With no `speakers` and every balloon `tail: none` the
  balloons sit in a grid of up to four, each with its `label` under it (the lettering
  sheet). A balloon with no `by` and no `from` must say `"tail": "none"`; so must a
  `thought` that is to have no trail.
* **A `label` goes above a balloon whose tail leaves from below**, under it otherwise.
* **The shape is fitted line by line.** The text is wrapped at several widths and the
  smallest superellipse holding every line's corners wins, for `aspect` 1.9 (wide),
  1.25 (round) or 0.85 (tall) to one; `roundness` 1 is exponent 2, 0 is exponent 10.
  `tintin` with `corners: round` is a rounded rectangle whose corner radius is 0.3 body-text
  sizes, small and the same on every balloon of the drawing (as Hergé's are), never a share of the
  balloon's own size; a `roundness` superellipse keeps its exponent.
* **`butted`** clips the outline 16 % of its half-size beyond the frame. `top` is only for
  the first balloon (and the first caption) and not when a caption holds the corner;
  `bottom` only for the last balloon of a drawing with no speakers. A `tintin` caption is
  butted into the top-left corner, which turns the frame on.
* **Captions** with a tail, or with `by`, `from` or `joined`, are refused with a pointer; they
  stack from the top-left corner, in the order written.
* **Theme keys are roles**, as `[sequence] lifeline` is: `[balloons] stroke` (`step`),
  `shout_stroke` (`emphasis`) and `whisper_stroke` (`note`), because weight and dash live
  in a role. Balloons are not filled: the outline and its tail are one stroke, so no
  paper colour is needed.
* **`*italic*`** is parsed only where a kind asks (`wrap(..., italic=True)`), so a stray
  asterisk in another kind's label stays text. `Span` and `TextSpan` gained a `style`,
  drawn as `font-style`, measured upright. The embedding-safety check's `style="..."`
  pattern had matched inside `font-style`; it no longer does.
* **The script** numbers balloons but not captions (`CAPTION:`); an off-panel voice is
  `VOICE (off, left)`, a joined beat `(cont'd)`, a balloon with no speaker `VOICE`, a
  `label` follows in square brackets. Inline markers other than the asterisks are
  dropped. `¡` and `¿` spell as `!` and `?` in ASCII.
* **Interaction:** each balloon is item `balloon:<index>` (a joined chain is one item,
  its first) and each speaker `speaker:<id>`, touching its balloons.

References: `balloons-cafe` (use case 1), `-says-thinks` (2, with figures), `-pager` (3,
with a caption), `-offpanel` (4, in the `tintin` style with butted balloons and capitals)
`-lettering` (each type and each tail: curved, straight, snake, bolt, in a column per speaker),
`-rounded` (a rounded square, `roundness` 0.35; `-pager` uses `corners: square`, `-says-thinks` `trail: touching`) and `-tintin` (an exchange in the `tintin` style:
notched corners, bolt tails, a thought, a caption butted into the top corner, capitals, figures).
