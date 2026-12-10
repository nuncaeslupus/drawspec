// The playground's editor: CodeMirror 6 (vendored as codemirror.js, `make editor`)
// with completions and hover cards read from the JSON Schema (schema-help.js),
// and drawspec's own refusals shown as underlined lines with the message.

import {
  EditorView,
  EditorState,
  StateEffect,
  StateField,
  RangeSet,
  GutterMarker,
  basicSetup,
  json,
  keymap,
  indentWithTab,
  autocompletion,
  hoverTooltip,
  gutterLineClass,
  setDiagnostics,
  HighlightStyle,
  syntaxHighlighting,
  tags,
} from "./codemirror.js";
import { complete, describe, tokenEnd } from "./schema-help.js";

const theme = EditorView.theme({
  "&": { height: "100%", color: "var(--fg)", backgroundColor: "var(--panel)", fontSize: "13px" },
  ".cm-scroller": { fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace", lineHeight: "var(--lh)" },
  ".cm-content": { caretColor: "var(--fg)" },
  ".cm-gutters": { backgroundColor: "var(--bg)", color: "var(--muted)", borderRight: "1px solid var(--line)" },
  ".cm-activeLine, .cm-activeLineGutter": { backgroundColor: "color-mix(in srgb, var(--accent) 8%, transparent)" },
  ".cm-gutterElement.bad": { backgroundColor: "var(--bad)", color: "var(--panel)", fontWeight: "700" },
  "&.cm-focused": { outline: "2px solid var(--accent)", outlineOffset: "-2px" },
  "&.cm-focused .cm-selectionBackground, .cm-selectionBackground": { backgroundColor: "color-mix(in srgb, var(--accent) 25%, transparent) !important" },
  ".cm-tooltip": { backgroundColor: "var(--panel)", color: "var(--fg)", border: "1px solid var(--line)", borderRadius: "6px" },
  ".cm-tooltip-autocomplete > ul > li[aria-selected]": { backgroundColor: "var(--accent)", color: "var(--panel)" },
  ".cm-completionDetail": { color: "var(--muted)", fontStyle: "normal", marginLeft: "1em" },
  ".cm-tooltip-autocomplete > ul > li[aria-selected] .cm-completionDetail": { color: "inherit", opacity: "0.85" },
  ".cm-completionInfo": { maxWidth: "26em", padding: "6px 10px", lineHeight: "1.4" },
  ".ds-hover": { maxWidth: "28em", padding: "6px 10px", fontSize: "13px", lineHeight: "1.4" },
  ".ds-hover code": { fontWeight: "650" },
  ".ds-hover .type": { color: "var(--muted)", fontFamily: "ui-monospace, monospace", overflowWrap: "anywhere" },
});

// Colours by role, from the page's own palette, so light and dark both read.
const highlight = HighlightStyle.define([
  { tag: tags.propertyName, color: "var(--accent)" },
  { tag: tags.string, color: "var(--str)" },
  { tag: [tags.number, tags.bool, tags.null], color: "var(--lit)" },
  { tag: tags.invalid, color: "var(--bad)" },
]);

// Lines a refusal points at: the line number turns red.
const setMarked = StateEffect.define();
const bad = new (class extends GutterMarker {
  elementClass = "bad";
})();
const marked = StateField.define({
  create: () => RangeSet.empty,
  update(value, tr) {
    for (const e of tr.effects) if (e.is(setMarked)) return e.value;
    return tr.docChanged ? RangeSet.empty : value;
  },
  provide: (f) => gutterLineClass.from(f),
});

/**
 * Mount an editor in `parent`. `getSchema()` returns the loaded JSON Schema or
 * null (completions wait for it); `onChange()` runs on every edit.
 */
export function createEditor(parent, { getSchema, onChange, label }) {
  let quiet = false; // a replacement from the page, not an edit
  const source = (context) => {
    const schema = getSchema();
    if (!schema) return null;
    const text = context.state.doc.toString();
    const found = complete(schema, text, context.pos);
    if (!found) return null;
    if (!context.explicit && found.from === context.pos && !/[{,[:]\s*$/.test(text.slice(0, context.pos))) return null;
    const skip = found.skip ?? 0;
    return {
      from: found.from + skip,
      to: context.pos,
      filter: true,
      options: found.options.map((o) => ({
        label: o.label,
        detail: o.detail,
        info: o.info || undefined,
        boost: o.boost ?? 0,
        type: o.label.startsWith('"') || o.label.startsWith("{") || o.label.startsWith("[") ? "constant" : "property",
        apply: (view, _completion, from, to) => {
          const start = from - skip;
          const doc = view.state.doc.toString();
          const { end, colon } = tokenEnd(doc, to, found.quoted);
          // A key that already has its colon keeps it, and its value.
          const insert = found.place === "key" && colon ? `"${o.label}"` : o.insert;
          const cursor = insert === o.insert ? (o.cursor ?? insert.length) : insert.length;
          view.dispatch({
            changes: { from: start, to: end, insert },
            selection: { anchor: start + cursor },
            userEvent: "input.complete",
          });
        },
      })),
      validFor: skip ? /^[\w$-]*$/ : /^"?[\w$-]*$/,
    };
  };

  const hover = hoverTooltip((view, pos) => {
    const schema = getSchema();
    if (!schema) return null;
    const field = describe(schema, view.state.doc.toString(), pos);
    if (!field) return null;
    return {
      pos: field.from,
      end: field.to,
      above: true,
      create() {
        const dom = document.createElement("div");
        dom.className = "ds-hover";
        const head = document.createElement("div");
        const name = document.createElement("code");
        name.textContent = field.name;
        head.append(name, field.required ? " · required" : "");
        const type = document.createElement("div");
        type.className = "type";
        type.textContent = field.type;
        const text = document.createElement("div");
        text.textContent = field.description;
        dom.append(head, type, text);
        return { dom };
      },
    };
  });

  const view = new EditorView({
    parent,
    state: EditorState.create({
      doc: "",
      extensions: [
        basicSetup,
        keymap.of([indentWithTab]),
        json(),
        syntaxHighlighting(highlight),
        theme,
        marked,
        autocompletion({ override: [source], activateOnTyping: true, icons: false }),
        hover,
        EditorState.tabSize.of(2),
        EditorView.contentAttributes.of({ id: "source", "aria-label": label }),
        EditorView.updateListener.of((u) => {
          if (u.docChanged && !quiet) onChange();
        }),
      ],
    }),
  });

  return {
    view,
    getText: () => view.state.doc.toString(),
    /** Replace the whole text; `onChange` does not run for this. */
    setText(text) {
      quiet = true;
      try {
        view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: text } });
      } finally {
        quiet = false;
      }
    },
    /** Mark lines (1-based) a refusal points at, each with its message underlined. */
    mark(lines) {
      const doc = view.state.doc;
      const valid = lines.filter((l) => l.line >= 1 && l.line <= doc.lines);
      const ranges = valid
        .map((l) => doc.line(l.line).from)
        .sort((a, b) => a - b)
        .filter((at, i, all) => i === 0 || all[i - 1] !== at)
        .map((at) => bad.range(at));
      const diagnostics = valid.map((l) => {
        const line = doc.line(l.line);
        const start = line.from + (line.text.length - line.text.trimStart().length);
        return { from: start, to: Math.max(start, line.to), severity: "error", message: l.message, source: "drawspec" };
      });
      view.dispatch(setDiagnostics(view.state, diagnostics), { effects: setMarked.of(RangeSet.of(ranges)) });
    },
    focus: () => view.focus(),
  };
}
