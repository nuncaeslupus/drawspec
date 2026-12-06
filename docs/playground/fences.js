// The client-side fallback: a page that cannot pre-render turns its drawspec
// fences into drawings when it loads, Mermaid-style.
//
//   <script type="module">
//     import { renderFences } from "https://nuncaeslupus.github.io/drawspec/docs/playground/fences.js";
//     renderFences();
//   </script>
//
// A fence is `<pre><code class="language-drawspec">` (what Python-Markdown,
// marked, markdown-it and GitHub's renderer write for ```drawspec) or
// `<pre class="drawspec">`. Each becomes `<div class="drawspec">` holding the
// inline SVG, the same bytes `drawspec render` writes. A fence drawspec refuses
// stays as code, marked `drawspec-error`, with the message after it.
//
// The reader pays for the runtime (Pyodide, about 7 MB, cached after the first
// visit), and only when the page has a fence. Pre-render where you can: the
// MkDocs plugin, or `drawspec build`.
//
// Options: theme (a bundled theme name), items (data-ds-* tags), interact
// (items, and interact.js on every drawing), root (default document), ds (an
// already loaded drawspec.js instance), loadOptions (for load()). Resolves
// {drawn, refused}.

import { load } from "./drawspec.js";
import { enhance } from "./interact.js";

export const SELECTOR = "pre > code.language-drawspec, pre.drawspec";

export async function renderFences({
  root = document,
  theme = null,
  items = false,
  interact = false,
  ds = null,
  loadOptions = {},
} = {}) {
  const blocks = [...new Set([...root.querySelectorAll(SELECTOR)].map((el) => el.closest("pre")))];
  const result = { drawn: 0, refused: 0 };
  if (!blocks.length) return result;
  ds ??= await load(loadOptions);
  for (const pre of blocks) {
    // One at a time: drawspec.js keeps only the latest waiting request.
    const answer = await ds.render(pre.textContent, { theme, items: items || interact });
    if (answer.svg) {
      const div = pre.ownerDocument.createElement("div");
      div.className = "drawspec";
      div.innerHTML = answer.svg;
      pre.replaceWith(div);
      if (interact) enhance(div.querySelector("svg"));
      result.drawn += 1;
    } else if (answer.error) {
      pre.classList.add("drawspec-error");
      const note = pre.ownerDocument.createElement("p");
      note.className = "drawspec-error";
      const where = answer.error.pointer ? ` (at ${answer.error.pointer})` : "";
      note.textContent = `drawspec: ${answer.error.message}${where}`;
      pre.after(note);
      result.refused += 1;
    }
  }
  return result;
}
