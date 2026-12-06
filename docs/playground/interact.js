// Light interactivity for a drawspec SVG rendered with items (`render --items`).
//
//   import { enhance } from "./interact.js";
//   const dispose = enhance(svgElement, { hover: true, focus: true, onChange });
//   dispose();  // back to the static drawing
//
// Hovering or focusing an item highlights it with what it touches (a node with
// its edges, an edge with its two nodes, a group with its members) and fades
// everything else. Only opacity
// changes, never a colour, so any theme reads the same. An SVG without
// `data-ds-item` attributes is left alone. `onChange(key)` hears each change of
// highlight: the item's key (`node:T1`, `edge:3`), or null when it clears.
//
// Stepping, for drawings whose order means something (sequence, gitgraph):
//
//   const handle = enhance(svgElement, { step: true });
//   handle.next(); handle.previous(); handle.reset();  // handle.step, handle.steps
//   handle();  // still the dispose function
//
// Step k (0..steps, where steps is the number of edges) shows the edges with
// index below k, in `edge:<n>` order, and the nodes they touch, and fades the
// rest the same way a highlight does. Without edges, the steps are the
// `item:` or `stage:` entries (a timeline, a journey), in drawn order. Step 0 is the whole drawing, unfaded.
// While a step above 0 is showing, hover and focus highlighting is suspended
// (focus still moves); back at step 0 it works again. Each method returns the
// step now showing; next() at the last step and previous() at 0 stay put.

const FADE = 0.18;
const HIGHLIGHT = "ds-highlight";
const SHAPES = "rect, ellipse, circle, polygon, polyline, path, line, text";

export function enhance(
  svg,
  { hover = true, focus = true, step: stepping = false, onChange = () => {} } = {},
) {
  const tagged = [...svg.querySelectorAll("[data-ds-item]")];
  if (!tagged.length) return handle(() => {}, stepping ? () => 0 : null, 0, () => 0);

  const byItem = new Map();
  const touches = new Map();
  const link = (a, b) => {
    if (!touches.has(a)) touches.set(a, new Set());
    touches.get(a).add(b);
  };
  for (const element of tagged) {
    const key = element.getAttribute("data-ds-item");
    if (!byItem.has(key)) byItem.set(key, []);
    byItem.get(key).push(element);
    const from = element.getAttribute("data-ds-from");
    const to = element.getAttribute("data-ds-to");
    // `data-ds-also`: a JSON array of further nodes the same stroke joins.
    let also = [];
    try {
      also = JSON.parse(element.getAttribute("data-ds-also") ?? "[]");
    } catch {}
    for (const end of from === null ? [] : [from, to, ...also]) {
      link(`node:${end}`, key);
      link(key, `node:${end}`);
    }
    // `data-ds-with`: a JSON array of other items, by key, lit with this one
    // (a group's members, a span's entries); the relation goes both ways.
    let together = [];
    try {
      together = JSON.parse(element.getAttribute("data-ds-with") ?? "[]");
    } catch {}
    for (const other of together) {
      link(other, key);
      link(key, other);
    }
  }
  // Everything drawn, patterns' insides excepted: what fades.
  const drawn = [...svg.querySelectorAll(SHAPES)].filter((e) => !e.closest("defs"));
  const opacity = new Map(drawn.map((e) => [e, e.style.opacity]));
  // A box drawn as an outline only takes the pointer on its line; make its
  // inside count too, so hovering anywhere on a node finds it.
  const boxes = tagged.filter(
    (e) => !e.hasAttribute("data-ds-from") && !e.getAttribute("data-ds-item").startsWith("edge:"),
  );
  const pointer = new Map(boxes.map((e) => [e, e.style.pointerEvents]));
  if (hover) for (const box of boxes) box.style.pointerEvents = "all";

  // Faded relative to where each element started: a hidden one stays hidden.
  const faded = (e) => {
    const start = opacity.get(e);
    return String((start === "" ? 1 : parseFloat(start)) * FADE);
  };

  // Hover and focus each hold an item; the pointer wins while both do, and
  // when one lets go the other's item shows again.
  let hovered = null;
  let focused = null;
  let current = null;
  // Edges in their `edge:<n>` order; step k shows the first k. A drawing with no
  // edges but entries read in order (a timeline's items, a journey's stages)
  // steps through those instead, in the order they are drawn.
  let edges = [...byItem.keys()]
    .filter((key) => key.startsWith("edge:"))
    .sort((a, b) => a.slice(5) - b.slice(5));
  if (!edges.length) {
    edges = [...byItem.keys()].filter((key) => /^(item|stage):/.test(key));
  }
  let step = 0;
  let painted = false; // a step's fade is on the drawing
  function update() {
    if (step > 0) return showStep();
    if (painted) restore();
    const key = hovered ?? focused;
    key === null ? clear() : show(key);
  }
  function paint(lit, highlight) {
    for (const element of drawn) {
      const on = lit.has(element.getAttribute("data-ds-item"));
      element.classList.toggle(HIGHLIGHT, highlight && on);
      element.style.opacity = on ? opacity.get(element) : faded(element);
    }
  }
  function restore() {
    painted = false;
    for (const element of drawn) {
      element.classList.remove(HIGHLIGHT);
      element.style.opacity = opacity.get(element);
    }
  }
  function show(key) {
    if (key === current) return;
    current = key;
    paint(new Set([key, ...(touches.get(key) || [])]), true);
    onChange(key);
  }
  function clear() {
    if (current === null) return;
    current = null;
    restore();
    onChange(null);
  }
  function showStep() {
    clear();
    if (step === 0) return; // onChange(null) reset or disposed the stepper
    const lit = new Set();
    for (const key of edges.slice(0, step)) {
      lit.add(key);
      for (const end of touches.get(key) || []) lit.add(end);
    }
    paint(lit, false);
    painted = true;
  }
  const goTo = (k) => {
    step = Math.max(0, Math.min(edges.length, k));
    update();
    return step;
  };
  const keyOf = (target) => target?.closest?.("[data-ds-item]")?.getAttribute("data-ds-item");

  const listeners = [];
  const on = (type, handler) => {
    svg.addEventListener(type, handler);
    listeners.push([type, handler]);
  };
  if (hover) {
    on("pointerover", (event) => {
      hovered = keyOf(event.target) ?? null;
      update();
    });
    on("pointerleave", () => {
      hovered = null;
      update();
    });
  }

  // One tab stop per item that is not an edge: its first drawn element.
  const stops = [];
  if (focus) {
    for (const [key, elements] of byItem) {
      if (key.startsWith("edge:")) continue;
      const stop = elements[0];
      stops.push([stop, stop.getAttribute("tabindex")]);
      stop.setAttribute("tabindex", "0");
    }
    on("focusin", (event) => {
      focused = keyOf(event.target) ?? null;
      update();
    });
    on("focusout", () => {
      focused = null;
      update();
    });
  }

  function dispose() {
    for (const [type, handler] of listeners) svg.removeEventListener(type, handler);
    step = 0;
    if (painted) restore();
    clear();
    for (const [box, before] of pointer) box.style.pointerEvents = before;
    for (const [stop, before] of stops) {
      before === null ? stop.removeAttribute("tabindex") : stop.setAttribute("tabindex", before);
    }
  }
  return handle(dispose, stepping ? goTo : null, edges.length, () => step);
}

// The dispose function, carrying the stepping methods when stepping is on.
function handle(dispose, goTo, steps, now) {
  if (goTo === null) return dispose;
  return Object.defineProperties(dispose, {
    next: { value: () => goTo(now() + 1) },
    previous: { value: () => goTo(now() - 1) },
    reset: { value: () => goTo(0) },
    step: { get: now },
    steps: { value: steps },
  });
}
