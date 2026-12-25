// Byte-equality of drawspec's output under Pyodide and under CPython.
//
// Usage: node tools/pyodide/parity.mjs <wheel> <native.json>   (from the repository root)
// Env:   FONTTOOLS_WHEEL=<local .whl>  install fonttools from a file instead of the CDN
//        PYODIDE_INDEX_URL=<url|dir>   load Pyodide's runtime from somewhere else
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { loadPyodide } from "pyodide";

const [wheelPath, nativePath] = process.argv.slice(2);
const REFERENCE = "docs/reference";
const t0 = performance.now();

// unpackArchive extracts into the working directory unless told where site-packages is.
const SITE = "/lib/python3.13/site-packages";
const unpackWheel = (path) => pyodide.unpackArchive(bytes(path), "wheel", { extractDir: SITE });
// Pyodide rejects a Node Buffer; hand it a plain Uint8Array.
const bytes = (path) => new Uint8Array(readFileSync(path));

const native = JSON.parse(readFileSync(nativePath, "utf8"));
const pyodide = await loadPyodide(
  process.env.PYODIDE_INDEX_URL ? { indexURL: process.env.PYODIDE_INDEX_URL } : {},
);
if (process.env.FONTTOOLS_WHEEL) {
  unpackWheel(process.env.FONTTOOLS_WHEEL);
} else {
  await pyodide.loadPackage("fonttools");
}
unpackWheel(wheelPath);
pyodide.pyimport("importlib").invalidate_caches();

// Theme files a document names by relative path live under docs/reference; mount them
// at the same relative path and work from the root so they resolve as they do natively.
const ROOT = "/work";
for (const sub of readdirSync(REFERENCE, { withFileTypes: true })) {
  if (!sub.isDirectory()) continue;
  const dir = join(REFERENCE, sub.name);
  pyodide.FS.mkdirTree(`${ROOT}/${dir}`);
  for (const f of readdirSync(dir, { withFileTypes: true })) {
    if (f.isFile()) {
      pyodide.FS.writeFile(`${ROOT}/${dir}/${f.name}`, readFileSync(join(dir, f.name)));
    }
  }
}
pyodide.FS.chdir(ROOT);
const tReady = performance.now();

const handle = pyodide.pyimport("drawspec.browser").handle;
const names = readdirSync(REFERENCE)
  .filter((n) => n.endsWith(".json"))
  .sort();
const mismatches = [];
const errors = [];
for (const name of names) {
  const document = readFileSync(join(REFERENCE, name), "utf8");
  const got = handle(JSON.stringify({ document, output: "svg" }));
  const want = native[name];
  const error = JSON.parse(got).error;
  if (error) errors.push(`${name}: ${error.type}`);
  if (got !== want) mismatches.push({ name, got, want });
}

function context(want, got) {
  let i = 0;
  while (i < want.length && want[i] === got[i]) i++;
  const cut = (s) => JSON.stringify(s.slice(Math.max(0, i - 60), i + 80));
  return `first difference at char ${i}\n  native : ${cut(want)}\n  pyodide: ${cut(got)}`;
}

// A drawing's id prefix is a digest of its full-precision geometry, so a last-bit
// float difference (libm sin/cos) changes every id while the SVG, rounded for output,
// is otherwise identical. Say which kind of mismatch it is.
const stripIds = (s) => s.replace(/ds[0-9a-f]{10}/g, "ds");
const idOnly = mismatches.filter((m) => stripIds(m.want) === stripIds(m.got));
if (mismatches.length) {
  console.log(`of which differ only in the generated id prefix: ${idOnly.length}`);
}

const sec = (ms) => (ms / 1000).toFixed(1);
console.log(`documents: ${names.length} (${errors.length} answered with an error)`);
if (errors.length) console.log(errors.join("\n"));
console.log(`pyodide_svg_mismatches: ${mismatches.length}`);
if (mismatches.length) {
  const m = mismatches[0];
  console.log(`first differing document: ${m.name}\n${(idOnly.includes(m) ? context(m.want, m.got) : context(stripIds(m.want), stripIds(m.got)))}`);
  console.log(`all: ${mismatches.map((x) => x.name).join(", ")}`);
}
console.log(
  `timing: boot+install ${sec(tReady - t0)}s, render ${sec(performance.now() - tReady)}s, total ${sec(performance.now() - t0)}s`,
);
// The same refusal on both sides is no drawing at all, so it proves nothing.
process.exit(mismatches.length || errors.length || !names.length ? 1 : 0);
