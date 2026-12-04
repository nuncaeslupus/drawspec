// Light interactivity for a drawspec SVG rendered with items (`render --items`).
//
//   import { enhance } from "./interact.js";
//   const dispose = enhance(svgElement, { hover: true, focus: true, onChange });
//   dispose();  // back to the static drawing
//
// Hovering or focusing an item highlights it with what it touches (a node with
// its edges, an edge with its two nodes) and fades everything else. Only opacity
// changes, never a colour, so any theme reads the same. An SVG without
// `data-ds-item` attributes is left alone. `onChange(key)` hears each change of
// highlight: the item's key (`node:T1`, `edge:3`), or null when it clears.

const FADED = "0.18";
const HIGHLIGHT = "ds-highlight";
const SHAPES = "rect, ellipse, circle, polygon, polyline, path, line, text";

export function enhance(svg, { hover = true, focus = true, onChange = () => {} } = {}) {
  const tagged = [...svg.querySelectorAll("[data-ds-item]")];
  if (!tagged.length) return () => {};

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
    for (const end of from === null ? [] : [from, to]) {
      link(`node:${end}`, key);
      link(key, `node:${end}`);
    }
  }
  // Everything drawn, patterns' insides excepted: what fades.
  const drawn = [...svg.querySelectorAll(SHAPES)].filter((e) => !e.closest("defs"));
  const opacity = new Map(drawn.map((e) => [e, e.style.opacity]));
  // A box drawn as an outline only takes the pointer on its line; make its
  // inside count too, so hovering anywhere on a node finds it.
  const boxes = tagged.filter((e) => e.getAttribute("data-ds-item").startsWith("node:"));
  const pointer = new Map(boxes.map((e) => [e, e.style.pointerEvents]));
  if (hover) for (const box of boxes) box.style.pointerEvents = "all";

  let current = null;
  function show(key) {
    if (key === current) return;
    current = key;
    const lit = new Set([key, ...(touches.get(key) || [])]);
    for (const element of drawn) {
      const on = lit.has(element.getAttribute("data-ds-item"));
      element.classList.toggle(HIGHLIGHT, on);
      element.style.opacity = on ? opacity.get(element) : FADED;
    }
    onChange(key);
  }
  function clear() {
    if (current === null) return;
    current = null;
    for (const element of drawn) {
      element.classList.remove(HIGHLIGHT);
      element.style.opacity = opacity.get(element);
    }
    onChange(null);
  }
  const keyOf = (target) => target?.closest?.("[data-ds-item]")?.getAttribute("data-ds-item");

  const listeners = [];
  const on = (type, handler) => {
    svg.addEventListener(type, handler);
    listeners.push([type, handler]);
  };
  if (hover) {
    on("pointerover", (event) => {
      const key = keyOf(event.target);
      key ? show(key) : clear();
    });
    on("pointerleave", clear);
  }

  // One tab stop per node: its first drawn element.
  const stops = [];
  if (focus) {
    for (const [key, elements] of byItem) {
      if (!key.startsWith("node:")) continue;
      const stop = elements[0];
      stops.push([stop, stop.getAttribute("tabindex")]);
      stop.setAttribute("tabindex", "0");
    }
    on("focusin", (event) => {
      const key = keyOf(event.target);
      if (key) show(key);
    });
    on("focusout", clear);
  }

  return function dispose() {
    for (const [type, handler] of listeners) svg.removeEventListener(type, handler);
    clear();
    for (const [box, before] of pointer) box.style.pointerEvents = before;
    for (const [stop, before] of stops) {
      before === null ? stop.removeAttribute("tabindex") : stop.setAttribute("tabindex", before);
    }
  };
}
