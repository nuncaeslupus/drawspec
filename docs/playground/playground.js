// The playground page: wires the editor, the pickers and the share link to drawspec.js.
//
// Page config comes from the query string so a test or a mirror can point the
// runtime at local files: ?indexURL=...&wheelURL=...&fonttoolsURL=...
//
// Share URL: `#v1:` + base64url(deflate-raw(JSON {doc, theme, view, collapsed?})).

import { load } from "./drawspec.js";
import { enhance } from "./interact.js";
import { createEditor } from "./editor.js";
import { cheatSheet, kindOf as kindNamed } from "./schema-help.js";

const DEBOUNCE_MS = 300;
const SHARE_PREFIX = "#v1:";
const STAGES = {
  pyodide: "loading Python",
  fonttools: "loading fonttools",
  drawspec: "installing drawspec",
};

const $ = (id) => document.getElementById(id);
const el = {
  kind: $("kind"),
  theme: $("theme"),
  view: $("view"),
  interactive: $("interactive"),
  dark: $("dark"),
  share: $("share"),
  status: $("status"),
  editor: $("editor"),
  cheat: $("cheat"),
  sheet: $("sheet"),
  drawing: $("drawing"),
  messages: $("messages"),
  hint: $("hint"),
  stepper: $("stepper"),
  branches: $("branches"),
  previous: $("previous"),
  step: $("step"),
  stepStatus: $("step-status"),
};

// Kinds whose order means something: the Step and Previous buttons appear for them.
const STEPPED_KINDS = new Set(["sequence", "gitgraph", "cycle", "timeline", "journey"]);

const params = new URLSearchParams(location.search);
const loadOptions = {};
// The JSON Schema the editor completes from; Pages serves it from the repository root.
const schemaURL = params.get("schemaURL") ?? new URL("../../schema/drawspec-v1.schema.json", import.meta.url).href;
for (const key of ["indexURL", "wheelURL", "fonttoolsURL"]) {
  if (params.has(key)) loadOptions[key] = params.get(key);
}

const state = { view: "svg", collapsed: [], interactive: true, dispose: () => {}, ds: null, timer: 0, schema: null, sheetKind: null, firstRenderDone: false, restoreError: null, generation: 0 };
const startedAt = performance.now();

// ---- storage that may be unavailable ---------------------------------------

const remember = (key, value) => {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* private window or blocked storage: the page works without it */
  }
};
const recall = (key) => {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
};

// ---- light / dark -----------------------------------------------------------

// The page follows the system's light or dark until the reader presses Dark;
// only that press is remembered. (The old key saved the system value on every
// visit, which froze the page in whatever the system was the first time.)
const DARK_KEY = "drawspec-playground-dark-choice";
const systemDark = matchMedia("(prefers-color-scheme: dark)");

function setDark(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  el.dark.setAttribute("aria-pressed", String(dark));
}
// Held here too, so a press still counts when storage refuses the write.
let darkChoice = recall(DARK_KEY);
setDark(darkChoice === null ? systemDark.matches : darkChoice === "1");
systemDark.addEventListener("change", (event) => {
  if (darkChoice === null) setDark(event.matches);
});
el.dark.addEventListener("click", () => {
  const dark = el.dark.getAttribute("aria-pressed") !== "true";
  setDark(dark);
  darkChoice = dark ? "1" : "0";
  remember(DARK_KEY, darkChoice);
});

// ---- JSON pointer -> line ---------------------------------------------------

// Maps every JSON pointer in `text` to the offset where its value starts. A text
// that stops being JSON part-way still yields the pointers read so far.
function pointerOffsets(text) {
  const offsets = new Map();
  let i = 0;
  const ws = () => {
    while (i < text.length && " \t\r\n".includes(text[i])) i++;
  };
  const string = () => {
    const from = i++;
    while (i < text.length && text[i] !== '"') i += text[i] === "\\" ? 2 : 1;
    if (i >= text.length) throw new SyntaxError("unterminated string");
    i++;
    return JSON.parse(text.slice(from, i));
  };
  const value = (pointer) => {
    ws();
    offsets.set(pointer, i);
    const c = text[i];
    if (c === "{") {
      i++;
      ws();
      if (text[i] === "}") return void i++;
      for (;;) {
        ws();
        const key = string();
        ws();
        if (text[i++] !== ":") throw new SyntaxError("expected a colon");
        value(`${pointer}/${key.replaceAll("~", "~0").replaceAll("/", "~1")}`);
        ws();
        if (text[i] === ",") i++;
        else if (text[i] === "}") return void i++;
        else throw new SyntaxError("expected , or }");
      }
    } else if (c === "[") {
      i++;
      ws();
      if (text[i] === "]") return void i++;
      for (let n = 0; ; n++) {
        value(`${pointer}/${n}`);
        ws();
        if (text[i] === ",") i++;
        else if (text[i] === "]") return void i++;
        else throw new SyntaxError("expected , or ]");
      }
    } else if (c === '"') {
      string();
    } else {
      const from = i;
      while (i < text.length && !",}] \t\r\n".includes(text[i])) i++;
      if (i === from) throw new SyntaxError("expected a value");
    }
  };
  try {
    value("");
  } catch {
    /* keep what was read */
  }
  return offsets;
}

const lineAt = (text, offset) => text.slice(0, offset).split("\n").length;

// The 1-based line a pointer names in `text`, or the nearest enclosing value's
// line when the pointer names something absent (a missing field). null: no line.
export function lineForPointer(text, pointer, offsets = pointerOffsets(text)) {
  let p = pointer ?? "";
  while (p !== "" && !offsets.has(p)) p = p.slice(0, p.lastIndexOf("/"));
  return p === "" ? null : lineAt(text, offsets.get(p));
}

// ---- editor ------------------------------------------------------------------

const editor = createEditor(el.editor, {
  label: "drawspec JSON document",
  getSchema: () => state.schema,
  onChange: () => {
    state.collapsed = []; // an edit may renumber the edges: show the whole drawing again
    schedule();
    showSheet();
  },
});

// ---- messages and drawing ----------------------------------------------------

function showMessages(error, warnings, text) {
  const nodes = [];
  let marks = [];
  if (error) {
    const box = document.createElement("div");
    box.className = "error";
    box.setAttribute("role", "alert");
    const head = document.createElement("strong");
    head.textContent = error.message;
    box.append(head);
    const offsets = pointerOffsets(text);
    const found = []; // {line, message}
    const violations = error.violations?.length ? error.violations : [];
    const list = document.createElement("ul");
    for (const v of violations) {
      const line = lineForPointer(text, v.pointer, offsets);
      if (line !== null) found.push({ line, message: `${v.pointer || "(document)"}: ${v.message}` });
      const item = document.createElement("li");
      item.textContent = `${line === null ? "" : `line ${line}: `}${v.pointer || "(document)"} - ${v.message}`;
      list.append(item);
    }
    if (violations.length > 1) box.append(list);
    if (!found.length) {
      // A malformed document names its line in the message itself.
      const m = /line (\d+)/.exec(error.message);
      if (m) found.push({ line: Number(m[1]), message: error.message });
    }
    if (found.length && violations.length <= 1) {
      const where = document.createElement("div");
      where.textContent = `at line ${found[0].line}`;
      box.append(where);
    }
    if (found.length === 1 && !violations.length) found[0].message = error.message;
    else if (found.length === 1) found[0].message = `${error.message}\n${found[0].message}`;
    marks = found;
    nodes.push(box);
  }
  for (const warning of warnings ?? []) {
    const box = document.createElement("div");
    box.className = "warning";
    box.textContent = `warning: ${warning}`;
    nodes.push(box);
  }
  el.messages.replaceChildren(...nodes);
  el.messages.hidden = nodes.length === 0;
  editor.mark(marks);
}

function showOutput(result, text) {
  el.drawing.classList.remove("stale");
  state.dispose();
  state.dispose = () => {};
  showHint(null);
  if (result.svg !== undefined) {
    el.drawing.innerHTML = result.svg;
    const svg = el.drawing.querySelector("svg");
    const step = STEPPED_KINDS.has(kindOf(text));
    if (state.interactive && svg) state.dispose = enhance(svg, { step, onChange: (key) => showHint(key, text) });
  } else {
    const pre = document.createElement("pre");
    pre.textContent = result.text;
    el.drawing.replaceChildren(pre);
  }
  showStep();
}

function kindOf(text) {
  try {
    return JSON.parse(text)?.kind ?? null;
  } catch {
    return null;
  }
}

// ---- stepping -------------------------------------------------------------------

// The current handle steps when the drawing was enhanced with step: true, which
// only happens for a stepped kind, drawn, with Interactive on.
const stepping = () => typeof state.dispose.next === "function";

function showStep() {
  const on = stepping();
  el.stepper.hidden = !on;
  if (!on) return;
  const { step, steps } = state.dispose;
  el.previous.disabled = step === 0;
  el.step.disabled = step >= steps;
  el.stepStatus.textContent = `Step ${step} of ${steps}`;
}

function move(forward) {
  if (!stepping()) return false;
  forward ? state.dispose.next() : state.dispose.previous();
  showStep();
  return true;
}

el.previous.addEventListener("click", () => move(false));
el.step.addEventListener("click", () => move(true));
el.drawing.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
  if (move(event.key === "ArrowRight")) event.preventDefault();
});

// The full text of a highlighted item, from the document it was drawn from: a
// label wrapped onto several lines, or cut short by its author, reads whole here.
function itemText(key, text) {
  let doc;
  try {
    doc = JSON.parse(text);
  } catch {
    return "";
  }
  const [kind, id] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
  if (kind === "node" && Array.isArray(doc.steps)) {
    // A gitgraph commit: by its id, or by its pointer when it has none.
    const step = id.startsWith("/steps/")
      ? doc.steps[Number(id.slice(7))]
      : doc.steps.find((s) => s && s.id === id);
    return step ? (step.text ?? step.id ?? "") : "";
  }
  if (kind === "node") {
    const nodes = NODE_ARRAYS.flatMap((name) => (Array.isArray(doc[name]) ? doc[name] : []));
    if (doc.hub && typeof doc.hub === "object") nodes.push(doc.hub);
    if (typeof doc.claim === "string") nodes.push({ id: "claim", text: doc.claim });
    const node = nodes.find((n) => n && n.id === id);
    return node ? `${id}: ${node.text ?? id}` : "";
  }
  if (doc.kind === "floorplan") {
    if (kind === "door") {
      const door = doc.doors?.[Number(id)];
      return door ? `${door.from} → ${door.to}` : "";
    }
    const room = Array.isArray(doc.rooms) ? doc.rooms.find((r) => r && r.id === id) : null;
    return room ? `${id}: ${room.text ?? id}` : "";
  }
  if (ENTRY_KINDS.includes(doc.kind) && ENTRY_ARRAYS[kind]) {
    const list = Array.isArray(doc[ENTRY_ARRAYS[kind]]) ? doc[ENTRY_ARRAYS[kind]] : [];
    const entry = list.find((e) => e && e.id === id) ?? list[Number(id)];
    return entry?.text ?? "";
  }
  if (doc.kind === "neuralnet") return neuralText(kind, id, doc);
  if (Array.isArray(doc.points)) {
    // An argument's connector: the point it rises from, by index.
    const point = doc.points[Number(id)];
    return point ? `${point.id} → ${point.on}` : "";
  }
  const edges = doc.edges ?? doc.transitions ?? doc.messages ?? doc.flows;
  if (!edges) {
    // Numbered from what the document writes (a wardley's needs, a pert's after,
    // a network's attachments): the drawing says which two things it joins.
    const drawn = el.drawing.querySelector(`[data-ds-item="${CSS.escape(key)}"]`);
    const from = drawn?.getAttribute("data-ds-from");
    const to = drawn?.getAttribute("data-ds-to");
    return from != null && to != null ? `${from} → ${to}` : "";
  }
  const edge = edges[Number(id)];
  if (!edge) return "";
  const words = edge.label ?? edge.event ?? edge.text ?? (doc.transitions ? edge.on : "") ?? "";
  return `${edge.from} → ${edge.to}${words ? `: ${words}` : ""}`;
}

// A neuralnet's piece, by its place: `layer:1`, a branch's box `layer:1.0.2`, `neuron:0.2`,
// `neuron:0.bias`, `link:0.2-1.0`, `edge:0` (a layer to the next) or `skip:0`.
function neuralText(kind, id, doc) {
  const layers = Array.isArray(doc.layers) ? doc.layers : [];
  const layerText = (index) => layers[index]?.text ?? layers[index]?.id ?? `layer ${Number(index) + 1}`;
  const neuronText = (place) => {
    const [layer, index] = place.split(".");
    if (index === "bias") return `${layerText(layer)}, bias`;
    return `${layerText(layer)}, ${layers[layer]?.labels?.[index] ?? Number(index) + 1}`;
  };
  if (kind === "layer") {
    const [layer, tower, index] = id.split(".");
    if (tower === undefined) return layerText(layer);
    return layers[layer]?.branches?.[tower]?.layers?.[index]?.text ?? "";
  }
  if (kind === "neuron") return neuronText(id);
  if (kind === "link") return id.split("-").map(neuronText).join(" → ");
  if (kind === "edge") return `${layerText(id)} → ${layerText(Number(id) + 1)}`;
  const skip = kind === "skip" ? doc.skips?.[id] : null;
  if (!skip) return "";
  const named = (name) => layers.find((layer) => layer?.id === name)?.text ?? name;
  return `${named(skip.from)} → ${named(skip.to)}${skip.text ? `: ${skip.text}` : ""}`;
}

// Where each kind keeps the things a `node:` key names.
// The list behind each entry of the maths kinds, by the item's name.
const ENTRY_ARRAYS = {
  wave: "waves",
  curve: "curves",
  region: "regions",
  mark: "marks",
  path: "paths",
  row: "rows",
};
const ENTRY_KINDS = ["waves", "distribution", "contour", "array", "walk"];

const NODE_ARRAYS = [
  "nodes",
  "states",
  "entities",
  "participants",
  "points",
  "actors",
  "usecases",
  "anchors",
  "components",
  "networks",
  "hosts",
  "activities",
  "vertices",
];

function showHint(key, text) {
  const words = key ? itemText(key, text).replace(/\s*\n\s*/g, " ") : "";
  el.hint.textContent = words;
  el.hint.hidden = !words;
}

// ---- rendering ----------------------------------------------------------------

async function render() {
  if (!state.ds) return;
  const generation = ++state.generation;
  const text = editor.getText();
  const theme = el.theme.value || undefined;
  // A theme with a sheet of its own is shown as its exported file; inline, a
  // drawing takes the page's ink and ground and the sheet would never show.
  const profile = examples.sheets?.includes(theme) ? "standalone" : "inline";
  const options = { theme, items: state.interactive, profile, collapse: state.collapsed };
  let result;
  try {
    result = await (state.view === "text" ? state.ds.renderText(text, options) : state.ds.render(text, options));
  } catch (error) {
    setStatus(`the runtime failed: ${error.message}`, true);
    firstRendered();
    return;
  }
  if (result.superseded) return;
  if (text !== editor.getText()) return; // a keystroke arrived; its own render follows
  if (result.error) {
    el.drawing.classList.add("stale");
    showMessages(result.error, result.warnings, text);
    setStatus("not drawn: see the message below the drawing");
    firstRendered();
    return;
  }
  showOutput(result, text);
  showBranches(result.branches);
  showMessages(null, result.warnings, text);
  setStatus("ready");
  firstRendered();
  if (result.svg !== undefined && theme && theme !== "default" && profile === "inline") {
    noteUnchangedTheme(text, theme, result.svg, generation);
  }
}

// The id namespace hashes the theme's name, so two drawings that differ only
// there are the same drawing.
const sameDrawing = (a, b) => a.replace(/\bds[0-9a-f]+/g, "ds") === b.replace(/\bds[0-9a-f]+/g, "ds");

/** Say so when the chosen theme draws this document exactly as the default does. */
async function noteUnchangedTheme(text, theme, svg, generation) {
  let plain;
  try {
    plain = await state.ds.render(text, { theme: "default", items: state.interactive });
  } catch (error) {
    setStatus(`the runtime failed: ${error.message}`, true);
    return;
  }
  if (plain.superseded || generation !== state.generation) return; // a newer render owns the status
  if (plain.svg !== undefined && sameDrawing(plain.svg, svg)) {
    setStatus(`ready: the ${theme} theme changes nothing in this drawing`);
  }
}

/** Signal the first render attempt, drawn or not, so a waiting test or tool need not time out. */
function firstRendered() {
  if (state.firstRenderDone) return;
  state.firstRenderDone = true;
  window.playgroundMetrics = { firstRenderMs: Math.round(performance.now()) };
}

function schedule() {
  clearTimeout(state.timer);
  state.timer = setTimeout(render, DEBOUNCE_MS);
}

function setStatus(message, failed = false) {
  el.status.textContent = message;
  el.status.classList.toggle("failed", failed);
}

// ---- folding a decision's branches -------------------------------------------------

/** One toggle per branch out of a `decision` step; a folded branch is redrawn as `…`. */
function showBranches(branches) {
  if (branches === undefined) return void (el.branches.hidden = true); // the text form folds nothing
  el.branches.hidden = !branches.length;
  if (!branches.length) return el.branches.replaceChildren();
  const label = document.createElement("span");
  label.textContent = "Branches";
  el.branches.replaceChildren(
    label,
    ...branches.map(({ index, label: name }) => {
      const folded = state.collapsed.includes(index);
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `${folded ? "▸" : "▾"} ${name || `edge ${index}`}`;
      button.setAttribute("aria-pressed", String(folded));
      button.title = folded ? "Show this branch again" : "Fold this branch into one … step";
      button.addEventListener("click", () => {
        state.collapsed = folded ? state.collapsed.filter((i) => i !== index) : [...state.collapsed, index];
        render();
      });
      return button;
    }),
  );
}

el.theme.addEventListener("change", render);
el.interactive.addEventListener("click", () => {
  state.interactive = !state.interactive;
  el.interactive.setAttribute("aria-pressed", String(state.interactive));
  render();
});
el.view.addEventListener("click", () => {
  state.view = state.view === "text" ? "svg" : "text";
  el.view.setAttribute("aria-pressed", String(state.view === "text"));
  render();
});

// ---- kinds and themes -----------------------------------------------------------

let examples = { kinds: [], themes: [], sheets: [] };

function loadExample(kind) {
  const entry = examples.kinds.find((k) => k.kind === kind);
  if (!entry) return;
  editor.setText(JSON.stringify(entry.document, null, 2));
  state.collapsed = [];
  showSheet();
  render();
}
el.kind.addEventListener("change", () => loadExample(el.kind.value));

function fillPickers() {
  el.kind.replaceChildren(
    ...examples.kinds.map(({ kind, purpose }) => {
      const option = new Option(kind, kind);
      option.title = purpose;
      return option;
    }),
  );
  el.theme.replaceChildren(...examples.themes.map((name) => new Option(name, name)));
  el.theme.value = examples.themes.includes("default") ? "default" : examples.themes[0];
}

// ---- share ------------------------------------------------------------------------

async function pipe(bytes, stream) {
  const out = new Response(new Blob([bytes]).stream().pipeThrough(stream));
  return new Uint8Array(await out.arrayBuffer());
}

const toBase64Url = (bytes) => {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000)); // spreading it all overflows the stack
  }
  return btoa(binary).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
};
const fromBase64Url = (text) => {
  const padded = text.replaceAll("-", "+").replaceAll("_", "/").padEnd(Math.ceil(text.length / 4) * 4, "=");
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
};

export async function encodeShare({ doc, theme, view, collapsed }) {
  const json = new TextEncoder().encode(JSON.stringify({ doc, theme, view, ...(collapsed?.length ? { collapsed } : {}) }));
  return SHARE_PREFIX + toBase64Url(await pipe(json, new CompressionStream("deflate-raw")));
}

export async function decodeShare(fragment) {
  if (!fragment.startsWith(SHARE_PREFIX)) return null;
  const bytes = await pipe(fromBase64Url(fragment.slice(SHARE_PREFIX.length)), new DecompressionStream("deflate-raw"));
  return JSON.parse(new TextDecoder().decode(bytes));
}

async function currentShare() {
  const text = editor.getText();
  let doc = text;
  try {
    doc = JSON.parse(text); // a parsed document is smaller; unparseable text is kept as typed
  } catch {
    /* share the text as typed */
  }
  return encodeShare({ doc, theme: el.theme.value, view: state.view, collapsed: state.collapsed });
}

el.share.addEventListener("click", async () => {
  let fragment;
  try {
    fragment = await currentShare();
  } catch (error) {
    setStatus(`could not make a link: ${error.message}`, true);
    return;
  }
  const url = `${location.origin}${location.pathname}${location.search}${fragment}`;
  history.replaceState(null, "", url);
  let copied = false;
  try {
    await navigator.clipboard.writeText(url);
    copied = true;
  } catch {
    /* no clipboard permission: the address bar holds the link */
  }
  setStatus(copied ? "link copied to the clipboard" : "link is in the address bar");
});

async function restoreShare() {
  if (!location.hash.startsWith(SHARE_PREFIX)) return false;
  try {
    const shared = await decodeShare(location.hash);
    editor.setText(typeof shared.doc === "string" ? shared.doc : JSON.stringify(shared.doc, null, 2));
    if (examples.themes.includes(shared.theme)) el.theme.value = shared.theme;
    state.view = shared.view === "text" ? "text" : "svg";
    state.collapsed = Array.isArray(shared.collapsed) ? shared.collapsed.filter(Number.isInteger) : [];
    el.view.setAttribute("aria-pressed", String(state.view === "text"));
    const kind = typeof shared.doc === "object" ? shared.doc?.kind : null;
    if (examples.kinds.some((k) => k.kind === kind)) el.kind.value = kind;
    return true;
  } catch (error) {
    state.restoreError = `could not read the shared link: ${error.message}`;
    setStatus(state.restoreError, true);
    return false;
  }
}

// ---- cheat sheet ------------------------------------------------------------------------

const SHEET_KEY = "drawspec-playground-cheat-sheet";

async function loadSchema() {
  try {
    const response = await fetch(schemaURL);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.schema = await response.json();
  } catch (error) {
    // The editor still edits; it only has nothing to suggest.
    console.warn(`drawspec playground: no schema, so no completions (${error.message})`);
    el.sheet.replaceChildren(Object.assign(document.createElement("p"), { textContent: "The field list could not be loaded." }));
    return;
  }
  state.sheetKind = null;
  showSheet();
}

function toggleSheet(open) {
  el.sheet.hidden = !open;
  el.cheat.setAttribute("aria-pressed", String(open));
  document.querySelector("main").classList.toggle("with-sheet", open);
  remember(SHEET_KEY, open ? "1" : "0");
  if (open) showSheet();
}
el.cheat.addEventListener("click", () => toggleSheet(el.sheet.hidden));

const make = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

/** Draw the cheat sheet for the document's kind; nothing to do while it is closed or unchanged. */
function showSheet() {
  if (el.sheet.hidden || !state.schema) return;
  const named = kindNamed(editor.getText());
  const entry = examples.kinds.find((k) => k.kind === named) ?? examples.kinds.find((k) => k.kind === el.kind.value);
  if (!entry || entry.kind === state.sheetKind) return;
  state.sheetKind = entry.kind;
  const sections = cheatSheet(state.schema, entry.kind, entry.samples);
  const fieldNode = (field) => {
    const head = make("div", { className: "head" }, make("code", { textContent: field.name }));
    if (field.required) head.append(make("span", { className: "required", textContent: "required" }));
    const node = make("li", { className: "field" }, head, make("div", { className: "type", textContent: field.type }));
    if (field.description) node.append(make("p", { textContent: field.description }));
    if (field.example) {
      const copy = make("button", { type: "button", className: "copy", textContent: "Copy", title: `Copy this ${field.name} to the clipboard` });
      copy.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(field.example);
          setStatus(`copied ${field.name}`);
        } catch {
          getSelection().selectAllChildren(pre);
          setStatus("selected: press Ctrl+C or ⌘C to copy");
        }
      });
      const pre = make("pre", { textContent: field.example });
      node.append(make("div", { className: "example" }, pre, copy));
    }
    return node;
  };
  const blocks = sections.map((section, index) => {
    const list = make("ul", {}, ...section.fields.map(fieldNode));
    if (section.common) return make("details", {}, make("summary", { textContent: section.title }), list);
    const title = make("h3");
    if (index === 0) title.textContent = "The document";
    else if (section.title.endsWith("[]")) title.append("Each item in ", make("code", { textContent: section.title }));
    else title.append(make("code", { textContent: section.title }));
    return make("section", {}, title, list);
  });
  el.sheet.replaceChildren(
    make("h2", { textContent: entry.kind }),
    make("p", { className: "purpose", textContent: entry.purpose ?? "" }),
    make("p", { className: "tip", textContent: "In the document, Ctrl+Space lists what fits where the cursor is; hovering a field describes it." }),
    ...blocks,
  );
  el.sheet.scrollTop = 0;
}

// ---- boot ---------------------------------------------------------------------------

async function boot() {
  examples = await (await fetch(new URL("./examples.json", import.meta.url))).json();
  fillPickers();
  if (!(await restoreShare())) {
    el.kind.value = "flow";
    loadExample("flow");
  }
  if (recall(SHEET_KEY) === "1") toggleSheet(true);
  loadSchema();

  let stage = "pyodide";
  const tick = () => {
    const seconds = Math.floor((performance.now() - startedAt) / 1000);
    const loading = `${STAGES[stage]}… ${seconds} s`;
    setStatus(state.restoreError ? `${state.restoreError}; ${loading}` : loading, Boolean(state.restoreError));
  };
  const timer = setInterval(tick, 250);
  tick();
  try {
    state.ds = await load({
      ...loadOptions,
      onProgress: (next) => {
        stage = next;
        tick();
      },
    });
  } catch (error) {
    clearInterval(timer);
    setStatus(`the runtime did not start: ${error.message}`, true);
    window.playgroundReady = { error: String(error.message) };
    return;
  }
  clearInterval(timer);
  for (const control of [el.kind, el.theme]) control.disabled = false;
  window.playgroundReady = {};
  await render();
  if (state.restoreError) setStatus(`${state.restoreError}; showing the flow example`, true);
}

window.playground = { render, currentShare, decodeShare, lineForPointer, view: editor.view, getText: editor.getText, setText: (text) => {
  editor.setText(text);
  schedule();
} };
boot();
