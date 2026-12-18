// What the editor knows about a document, read from the published JSON Schema
// (schema/drawspec-v1.schema.json, generated from the field tables): the fields
// and values a position accepts, a field's description, and each kind's cheat
// sheet. Nothing here is written by hand per kind, so a new kind or field shows
// up as soon as `make schema` runs.
//
// Pure functions over text and schema; editor.js wires them to CodeMirror.

// Fields every kind has, shown apart in the cheat sheet so a kind's own fields lead.
export const COMMON = new Set(["$schema", "version", "kind", "title", "description", "caption", "width", "height", "height_binding", "theme"]);

// ---- where the cursor is -------------------------------------------------------

/**
 * Scan `text` up to `pos` and say where the cursor stands.
 *
 * Tolerant of half-typed JSON: it never fails, it only stops. Returns
 * {path, place, key, prefix, from, seen} where `path` names the container the
 * cursor is in (keys and array indices), `place` is "key" (a field name goes
 * here), "value" (the value of `key`), "item" (an array element) or null, and
 * `prefix`/`from` are what has been typed of the current token and where it starts.
 */
export function locate(text, pos) {
  const stack = []; // {t: "o"|"a", key, state, index, seen}
  let i = 0;
  let partial = null; // {from, text, quoted}
  const valueDone = () => {
    const top = stack.at(-1);
    if (!top) return;
    if (top.t === "o") top.state = "after";
    else top.state = "after";
  };
  while (i < pos) {
    const c = text[i];
    if (c === " " || c === "\n" || c === "\r" || c === "\t") {
      i++;
      continue;
    }
    if (c === '"') {
      let j = i + 1;
      while (j < pos && text[j] !== '"') j += text[j] === "\\" ? 2 : 1;
      if (j >= pos) {
        partial = { from: i, text: text.slice(i + 1, pos), quoted: true };
        break;
      }
      const s = decode(text.slice(i + 1, j));
      const top = stack.at(-1);
      if (top?.t === "o" && top.state === "key") {
        top.key = s;
        top.seen.add(s);
        top.state = "colon";
      } else valueDone();
      i = j + 1;
      continue;
    }
    if (c === "{" || c === "[") {
      stack.push({ t: c === "{" ? "o" : "a", key: null, state: c === "{" ? "key" : "value", index: 0, seen: new Set() });
      i++;
      continue;
    }
    if (c === "}" || c === "]") {
      stack.pop();
      valueDone();
      i++;
      continue;
    }
    if (c === ":") {
      const top = stack.at(-1);
      if (top?.t === "o") top.state = "value";
      i++;
      continue;
    }
    if (c === ",") {
      const top = stack.at(-1);
      if (top?.t === "o") {
        top.state = "key";
        top.key = null;
      } else if (top) {
        top.index++;
        top.state = "value";
      }
      i++;
      continue;
    }
    // A bare word: a number, true, false, null, or a key typed without quotes.
    let j = i;
    while (j < pos && !/[ \n\r\t,:{}[\]"]/.test(text[j])) j++;
    if (j === i) j++; // a character JSON has no place for: step over it
    if (j >= pos) {
      partial = { from: i, text: text.slice(i, pos), quoted: false };
      break;
    }
    valueDone();
    i = j;
  }
  // The path of the container the cursor is in: each enclosing container's slot.
  const path = [];
  for (let n = 0; n < stack.length - 1; n++) {
    const f = stack[n];
    path.push(f.t === "o" ? f.key : f.index);
  }
  const top = stack.at(-1);
  let place = null;
  let key = null;
  if (top?.t === "o" && top.state === "key") place = "key";
  else if (top?.t === "o" && top.state === "value") {
    place = "value";
    key = top.key;
  } else if (top?.t === "a" && top.state === "value") {
    place = "item";
    key = top.index;
  }
  return {
    path,
    place,
    key,
    prefix: partial?.text ?? "",
    from: partial?.from ?? pos,
    quoted: partial?.quoted ?? false,
    seen: top?.t === "o" ? top.seen : new Set(),
  };
}

// A completed JSON string's value (`\u0074ype` is `type`); as written if malformed.
function decode(raw) {
  if (!raw.includes("\\")) return raw;
  try {
    return JSON.parse(`"${raw}"`);
  } catch {
    return raw;
  }
}

/**
 * Where a completion at `pos` should stop replacing: past the rest of the token
 * under the caret, its closing quote included, so `"spe|ech"` becomes one value.
 * `colon` is true when the token is a key that a colon already follows.
 */
export function tokenEnd(text, pos, quoted) {
  let end = pos;
  if (quoted) {
    while (end < text.length && text[end] !== '"' && text[end] !== "\n") end += text[end] === "\\" ? 2 : 1;
    if (text[end] === '"') end++;
  } else {
    while (end < text.length && /[\w.+-]/.test(text[end])) end++;
  }
  return { end: Math.min(end, text.length), colon: /^\s*:/.test(text.slice(end)) };
}

// ---- the schema at a path ---------------------------------------------------------

/** The kind a document names, read loosely so a half-typed document still has one. */
export function kindOf(text) {
  return /"kind"\s*:\s*"([^"\\]+)"/.exec(text)?.[1] ?? null;
}

const deref = (schema, node) => {
  let n = node;
  for (let hops = 0; n?.$ref && hops < 20; hops++) n = schema.$defs?.[n.$ref.replace("#/$defs/", "")];
  if (n && node?.description && !n.description) return { ...n, description: node.description };
  return n;
};

/** The schema branch for one kind, or null. */
export function kindSchema(schema, kind) {
  return schema.oneOf?.find((b) => b.properties?.kind?.enum?.includes(kind)) ?? null;
}

/** The schema a path names inside a kind's branch (keys and array indices), or null. */
export function schemaAt(schema, root, path) {
  let node = root;
  for (const step of path) {
    node = deref(schema, node);
    if (!node) return null;
    if (typeof step === "number") node = node.items;
    else node = node.properties?.[step];
  }
  return deref(schema, node) ?? null;
}

/** A field's one-line type, as the cheat sheet and the hover card show it. */
export function typeLabel(schema, node) {
  const n = deref(schema, node);
  if (!n) return "";
  if (n.const !== undefined) return JSON.stringify(n.const);
  if (n.enum) return n.enum.map((v) => JSON.stringify(v)).join(" | ");
  if (n.anyOf) return n.anyOf.map((b) => (b.$ref ? "object" : typeLabel(schema, b))).join(" | ");
  if (n.type === "array") {
    const item = deref(schema, n.items);
    const inner = n.items?.$ref ? "object" : typeLabel(schema, item) || "any";
    return `array of ${inner.includes("|") ? `(${inner})` : inner}`;
  }
  return Array.isArray(n.type) ? n.type.join(" | ") : (n.type ?? "");
}

// ---- completions ---------------------------------------------------------------

const valueText = (schema, node) => {
  const n = deref(schema, node);
  if (n?.type === "string") return '""';
  if (n?.type === "array") return "[]";
  if (n?.type === "object") return "{}";
  if (n?.type === "boolean" || n?.anyOf?.[0]?.type === "boolean") return "true";
  if (n?.const !== undefined) return JSON.stringify(n.const);
  return "";
};

/**
 * What may be typed at `pos`: {from, options} where each option is
 * {label, insert, cursor, detail, info}; `cursor` is the offset inside
 * `insert` where the caret goes. null when nothing fits.
 */
export function complete(schema, text, pos) {
  const kind = kindOf(text);
  const at = locate(text, pos);
  if (!at.place) return null;
  // Before a kind is chosen, the only useful completion is the kind itself.
  const root = kindSchema(schema, kind) ?? (at.path.length === 0 ? kindsRoot(schema) : null);
  if (!root) return null;
  const container = schemaAt(schema, root, at.path);
  if (!container) return null;

  if (at.place === "key") {
    const props = container.properties ?? {};
    const required = new Set(container.required ?? []);
    const options = Object.entries(props)
      .filter(([name]) => !at.seen.has(name) || at.prefix === name)
      .map(([name, sub]) => {
        const value = valueText(schema, sub);
        const insert = `"${name}": ${value}`;
        return {
          label: name,
          insert,
          cursor: value === '""' || value === "[]" || value === "{}" ? insert.length - 1 : insert.length,
          detail: `${typeLabel(schema, sub)}${required.has(name) ? " · required" : ""}`,
          info: deref(schema, sub)?.description ?? "",
          boost: required.has(name) ? 1 : COMMON.has(name) ? -1 : 0,
        };
      });
    // A key's label has no quotes, so what was typed is matched from after the quote.
    return options.length ? { from: at.from, skip: at.quoted ? 1 : 0, quoted: at.quoted, place: "key", options } : null;
  }

  const slot = at.place === "item" ? container.items : container.properties?.[at.key];
  const node = deref(schema, slot);
  if (!node) return null;
  const values = node.enum ?? (node.const !== undefined ? [node.const] : node.type === "boolean" || node.anyOf?.[0]?.type === "boolean" ? [true, false] : null);
  if (values) {
    return {
      from: at.from,
      quoted: at.quoted,
      options: values.map((v) => ({ label: JSON.stringify(v), insert: JSON.stringify(v), detail: "", info: node.description ?? "" })),
    };
  }
  const empty = valueText(schema, node);
  if (empty === "{}" || empty === "[]") {
    return { from: at.from, options: [{ label: empty, insert: empty, cursor: 1, detail: typeLabel(schema, node), info: node.description ?? "" }] };
  }
  return null;
}

// A stand-in root before the document names its kind: `kind` lists every kind.
const kindsRoot = (schema) => {
  const first = schema.oneOf?.[0];
  if (!first) return null;
  const kinds = schema.oneOf.flatMap((b) => b.properties?.kind?.enum ?? []);
  return { ...first, properties: { ...first.properties, kind: { type: "string", enum: kinds, description: "Which diagram this document draws." } } };
};

// ---- hover -------------------------------------------------------------------------

/**
 * The field under `pos`: {name, type, required, description, from, to}, or
 * null. Hovering a field's name or its value describes the field.
 */
export function describe(schema, text, pos) {
  const root = kindSchema(schema, kindOf(text)) ?? kindsRoot(schema);
  if (!root) return null;
  // Find the token under the pointer, then ask what stands at its start.
  let from = pos;
  let to = pos;
  const quoteBefore = text.lastIndexOf('"', pos - 1);
  const inString = quoteBefore >= 0 && locate(text, quoteBefore + 1).quoted && locate(text, pos).quoted;
  if (inString) {
    from = quoteBefore;
    to = text.indexOf('"', pos);
    if (to < 0) return null;
    to += 1;
  } else {
    while (from > 0 && /[\w.+-]/.test(text[from - 1])) from--;
    while (to < text.length && /[\w.+-]/.test(text[to])) to++;
    if (from === to) return null;
  }
  const at = locate(text, from);
  let path;
  let name;
  if (at.place === "key" && inString) {
    path = at.path;
    name = text.slice(from + 1, to - 1);
  } else if (at.place === "value" && at.key !== null) {
    path = at.path;
    name = at.key;
  } else return null;
  const container = schemaAt(schema, root, path);
  const field = container?.properties?.[name];
  if (!field) return null;
  return {
    name,
    type: typeLabel(schema, field),
    required: (container.required ?? []).includes(name),
    description: deref(schema, field)?.description ?? "",
    from,
    to,
  };
}

// ---- cheat sheet ---------------------------------------------------------------------

/**
 * A kind's cheat sheet: sections, each {title, fields}, starting with the
 * document's own fields, then one per kind of object the document holds (an
 * item in an array, or a nested object), each named by the path that reaches
 * it. A field is {name, type, required, description, example} where `example`
 * is `"name": value` (JSON text) from `samples`, a map from field path
 * (`balloons[].type`) to a value the kind's examples use, or null.
 */
export function cheatSheet(schema, kind, samples = {}) {
  const root = kindSchema(schema, kind);
  if (!root) return [];
  const sections = [];
  const sampleOf = (path, name) => (path in samples ? snippet(name, samples[path]) : null);
  // `ancestors`: the refs above this section, so a recursive object stops; a ref
  // reached by two paths (a chart's horizontal and vertical axis) shows under both.
  const walk = (node, label, isRoot, ancestors) => {
    const fields = [];
    const required = new Set(node.required ?? []);
    const later = [];
    for (const [name, sub] of Object.entries(node.properties ?? {})) {
      if (isRoot && COMMON.has(name)) continue;
      const path = isRoot ? name : `${label}.${name}`;
      fields.push({
        name,
        type: typeLabel(schema, sub),
        required: required.has(name),
        description: deref(schema, sub)?.description ?? "",
        example: sampleOf(path, name),
      });
      const many = sub.type === "array";
      const ref = (many ? sub.items : sub)?.$ref;
      if (ref && !ancestors.has(ref)) {
        later.push([deref(schema, many ? sub.items : sub), `${path}${many ? "[]" : ""}`, ref]);
      }
    }
    sections.push({ title: label, fields });
    for (const [n, l, r] of later) walk(n, l, false, new Set([...ancestors, r]));
  };
  walk(root, kind, true, new Set());
  const common = Object.entries(root.properties ?? {})
    .filter(([name]) => COMMON.has(name))
    .map(([name, sub]) => ({
      name,
      type: typeLabel(schema, sub),
      required: (root.required ?? []).includes(name),
      description: deref(schema, sub)?.description ?? "",
      example: sampleOf(name, name),
    }));
  sections.push({ title: "Fields every kind has", fields: common, common: true });
  return sections;
}

// `"name": value`; examples.json already keeps the value short and whole.
function snippet(name, value) {
  let body = JSON.stringify(value, null, 2);
  if (body.length > 400) body = JSON.stringify(value);
  return `"${name}": ${body}`;
}
