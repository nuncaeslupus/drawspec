// The parts of CodeMirror 6 the playground uses, bundled into one ES module
// (docs/playground/codemirror.js) by `make editor`. Every package is MIT licensed.
export { basicSetup } from "codemirror";
export { EditorView, hoverTooltip, keymap, gutterLineClass, GutterMarker } from "@codemirror/view";
export { EditorState, StateEffect, StateField, RangeSet } from "@codemirror/state";
export { json } from "@codemirror/lang-json";
export { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
export { tags } from "@lezer/highlight";
export { autocompletion, startCompletion } from "@codemirror/autocomplete";
export { indentWithTab } from "@codemirror/commands";
export { setDiagnostics } from "@codemirror/lint";
