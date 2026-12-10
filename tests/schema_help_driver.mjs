// Runs docs/playground/schema-help.js over the published schema for
// tests/test_playground.py and prints one JSON object of results.
//
//   node schema_help_driver.mjs <schema.json> <examples.json>

import { readFileSync } from "node:fs";
import { complete, describe, cheatSheet, tokenEnd, locate } from "../docs/playground/schema-help.js";

const schema = JSON.parse(readFileSync(process.argv[2], "utf8"));
const examples = JSON.parse(readFileSync(process.argv[3], "utf8"));
const at = (text) => text.length;
const labels = (text) => complete(schema, text, at(text))?.options.map((o) => o.label) ?? null;

const flow = '{"version": 1, "kind": "flow", "edges": [{"from": "a", "to": "b", "label": "yes"}]}';
const out = {
  kindless: labels('{"version": 1, "kind": "'),
  flowKeys: labels('{"version": 1, "kind": "flow", "'),
  edgeKeys: labels('{"version": 1, "kind": "flow", "edges": [{"from": "a", "'),
  nested: labels('{"version": 1, "kind": "chat", "header": {"'),
  booleans: labels('{"version": 1, "kind": "balloons", "figures": '),
  noKind: labels('{"version": 1, "nodes": [{"'),
  hoverKey: describe(schema, flow, flow.indexOf('"label"') + 2),
  hoverValue: describe(schema, flow, flow.indexOf('"yes"') + 2)?.name ?? null,
  hoverPunctuation: describe(schema, flow, flow.indexOf("[")),
  escapedKey: labels('{"kind": "balloons", "balloons": [{"\\u0074ype": '),
  oddSpace: Boolean(locate('{\u00a0"', 2)) && Boolean(locate('{\u00a0 "', 4)),
  midValue: tokenEnd('{"type": "spe', 13, true),
  midValueFull: tokenEnd('{"type": "speech"}', 13, true),
  keyWithColon: tokenEnd('{"nodes": []}', 3, true),
  keyColonNextLine: tokenEnd('{"nodes"\r\n  : []}', 3, true).colon,
  chartSections: cheatSheet(schema, "chart", {}).map((s) => s.title),
  sheets: Object.fromEntries(
    examples.kinds.map((k) => {
      const sections = cheatSheet(schema, k.kind, k.samples);
      const fields = sections.flatMap((s) => s.fields);
      return [k.kind, { sections: sections.map((s) => s.title), fields: fields.length, examples: fields.filter((f) => f.example).length }];
    }),
  ),
};
console.log(JSON.stringify(out));
