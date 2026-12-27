// Drives the playground page (docs/playground/index.html) in headless Chromium
// for tests/test_playground.py.
//
//   node playground_page_driver.cjs <base-url>
//
// Runs the scenarios below in one browser session and prints one JSON object
// {scenario: result} on stdout. The page is pointed at local Pyodide, wheel and
// fonttools files through query parameters. Exit 3: Playwright or Chromium is
// unavailable (the test skips, or fails under DRAWSPEC_REQUIRE_BROWSER=1).

let chromium;
try {
  ({ chromium } = require("playwright"));
} catch (error) {
  console.error(`playwright is not installed: ${error.message}`);
  process.exit(3);
}

const QUERY = "indexURL=./pyodide/&wheelURL=./drawspec.whl&fonttoolsURL=./fonttools.whl&schemaURL=./schema.json";

const SEQUENCE = {
  version: 1,
  kind: "sequence",
  participants: [
    { id: "a", text: "Alice" },
    { id: "b", text: "Bob" },
  ],
  messages: [{ from: "a", to: "b", text: "hello from a shared link" }],
};

async function open(browser, url) {
  const context = await browser.newContext({ deviceScaleFactor: 2 });
  const page = await context.newPage();
  page.on("pageerror", (error) => console.error(`pageerror: ${error.message}`));
  // Record every status line the page shows while it boots.
  await page.addInitScript(() => {
    window.__statuses = [];
    document.addEventListener("DOMContentLoaded", () => {
      const status = document.getElementById("status");
      const note = () => window.__statuses.push(status.textContent);
      new MutationObserver(note).observe(status, { childList: true, characterData: true, subtree: true });
      note();
    });
  });
  await page.goto(url);
  return page;
}

const settled = (page) =>
  page.waitForFunction("window.playgroundMetrics !== undefined || window.playgroundReady?.error", null, {
    timeout: 120000,
  });

const marked = (page) =>
  page.$$eval(".cm-lineNumbers .cm-gutterElement.bad", (cells) => cells.map((c) => Number(c.textContent)));

(async () => {
  let browser;
  try {
    browser = await chromium.launch();
  } catch (error) {
    console.error(`chromium would not launch: ${error.message}`);
    process.exit(3);
  }
  try {
    const base = `${process.argv[2]}/index.html`;
    const out = {};

    // 1. Cold first render, and the progress line while the runtime boots.
    const page = await open(browser, `${base}?${QUERY}`);
    await settled(page);
    const failure = await page.evaluate("window.playgroundReady?.error ?? null");
    if (failure) {
      console.log(JSON.stringify({ loadError: failure }));
      return;
    }
    out.firstRender = await page.evaluate(() => ({
      ms: window.playgroundMetrics.firstRenderMs,
      svg: document.querySelector("#drawing svg")?.outerHTML.slice(0, 40) ?? "",
    }));
    const statuses = await page.evaluate("window.__statuses");
    out.loading = { seen: statuses.some((s) => /^loading .*… \d+ s$/.test(s)), statuses: [...new Set(statuses)] };

    // 2. A refusal keeps the last drawing, dimmed, and marks the pointer's line.
    const bad = JSON.stringify(
      {
        version: 1,
        kind: "flow",
        nodes: [
          { id: "a", text: "Start" },
          { id: "b", text: "End" },
        ],
        edges: [{ from: "a", to: "nowhere" }],
      },
      null,
      2,
    );
    const expectedLine = bad.split("\n").findIndex((l) => l.includes('"nowhere"')) + 1;
    await page.fill("#source", bad);
    await page.waitForSelector(".messages .error", { timeout: 20000 });
    out.refusal = {
      expectedLine,
      markedLines: await marked(page),
      message: await page.innerText(".messages .error"),
      dimmed: await page.$eval("#drawing", (d) => d.classList.contains("stale")),
      svgKept: (await page.$("#drawing svg")) !== null,
    };
    await page.fill("#source", '{\n  "version": 1,\n  oops\n}');
    await page.waitForFunction(() => /not JSON/.test(document.querySelector(".messages .error")?.textContent ?? ""));
    out.refusal.malformedLine = 3;
    out.refusal.malformedMarked = await marked(page);
    out.refusal.malformedMessage = await page.innerText(".messages .error");

    // 2b. The editor: a refusal underlines its line; completions come from the
    //     schema for the document's kind; the cheat sheet lists that kind's fields.
    out.editor = { underlined: await page.$$eval(".cm-lintRange-error", (r) => r.length) };
    await page.fill("#source", '{\n  "version": 1,\n  "kind": "balloons",\n  "balloons": [\n    { "text": "hi", "type": ');
    await page.keyboard.press("End");
    await page.keyboard.press("Control+Space");
    await page.waitForSelector(".cm-tooltip-autocomplete", { timeout: 10000 });
    out.editor.values = await page.$$eval(".cm-tooltip-autocomplete li .cm-completionLabel", (l) => l.map((e) => e.textContent));
    await page.keyboard.press("Escape");
    await page.keyboard.type(', "');
    await page.keyboard.press("Control+Space");
    await page.waitForSelector(".cm-tooltip-autocomplete", { timeout: 10000 });
    out.editor.keys = await page.$$eval(".cm-tooltip-autocomplete li .cm-completionLabel", (l) => l.map((e) => e.textContent));
    await page.keyboard.type("tai");
    await page.waitForFunction(
      () => document.querySelector(".cm-tooltip-autocomplete li[aria-selected] .cm-completionLabel")?.textContent === "tail",
      null,
      { timeout: 10000 },
    );
    await page.waitForTimeout(150); // CodeMirror ignores Enter within 75 ms of the list changing
    await page.keyboard.press("Enter");
    out.editor.accepted = await page.evaluate(() => window.playground.getText());
    await page.click("#cheat");
    await page.waitForSelector("#sheet h2", { timeout: 10000 });
    out.editor.sheet = await page.evaluate(() => ({
      kind: document.querySelector("#sheet h2").textContent,
      sections: [...document.querySelectorAll("#sheet h3, #sheet summary")].map((h) => h.textContent),
      copies: document.querySelectorAll("#sheet .copy").length,
    }));
    await page.click("#cheat");

    // 3. Interactive: hover lights a node and its edge and shows its whole text;
    //    the toggle turns it off and the drawing goes back to plain.
    const LONG = "Check the order against the warehouse stock before it ships";
    const interactive = {
      version: 1,
      kind: "flow",
      nodes: [
        { id: "a", text: "Start" },
        { id: "b", text: LONG },
        { id: "c", text: "End" },
      ],
      edges: [
        { from: "a", to: "b" },
        { from: "b", to: "c", label: "in stock" },
      ],
    };
    await page.fill("#source", JSON.stringify(interactive, null, 2));
    await page.waitForSelector('#drawing svg [data-ds-item="node:b"]', { timeout: 20000 });
    const lit = (key) =>
      page.$$eval(`#drawing [data-ds-item="${key}"]`, (es) => es.some((e) => e.classList.contains("ds-highlight")));
    await page.hover('#drawing rect[data-ds-item="node:b"]', { force: true });
    out.interactive = {
      hoverB: { b: await lit("node:b"), edge0: await lit("edge:0"), c: await lit("node:c") },
      hint: await page.innerText("#hint"),
      longText: LONG,
      bLines: await page.$$eval('#drawing text[data-ds-item="node:b"]', (es) => es.length),
    };
    await page.mouse.move(0, 0);
    await page.click("#interactive");
    await page.waitForFunction(() => document.querySelector("#drawing svg") && !document.querySelector("#drawing [data-ds-item]"));
    await page.hover("#drawing rect", { force: true });
    out.interactive.off = {
      pressed: await page.getAttribute("#interactive", "aria-pressed"),
      highlighted: await page.$$eval("#drawing .ds-highlight", (es) => es.length),
      faded: await page.$$eval("#drawing svg *", (es) => es.filter((e) => e.style?.opacity).length),
      hintHidden: await page.$eval("#hint", (h) => h.hidden),
    };
    await page.click("#interactive");
    await page.waitForSelector('#drawing svg [data-ds-item="node:b"]', { timeout: 20000 });

    // A neuralnet has no node or edge arrays: its hints come from its layers.
    const net = {
      version: 1,
      kind: "neuralnet",
      layers: [{ text: "Input", size: 2, labels: ["x1", "x2"], bias: true }, { text: "Output", size: 1 }],
    };
    await page.fill("#source", JSON.stringify(net, null, 2));
    await page.waitForSelector('#drawing svg [data-ds-item="neuron:0.1"]', { timeout: 20000 });
    out.neuralHints = [];
    for (const key of ["neuron:0.1", "neuron:0.bias", "neuron:1.0", "layer:1", "link:0.1-1.0"]) {
      await page.$eval(`#drawing [data-ds-item="${key}"]`, (e) =>
        e.dispatchEvent(new PointerEvent("pointerover", { bubbles: true })));
      out.neuralHints.push(await page.innerText("#hint"));
    }
    await page.fill("#source", JSON.stringify(interactive, null, 2));
    await page.waitForSelector('#drawing svg [data-ds-item="node:b"]', { timeout: 20000 });

    // 5. Stepping: Step and Previous show for a sequence, not for a flow; they
    //    reveal the messages in order, the arrow keys drive them while the
    //    drawing has focus, and an edit starts again from step 0.
    out.step = { flowHidden: await page.$eval("#stepper", (s) => s.hidden) };
    const STEPPED = {
      version: 1,
      kind: "sequence",
      participants: ["a", "b", "c"].map((id) => ({ id, text: id.toUpperCase() })),
      messages: [
        { from: "a", to: "b", text: "one" },
        { from: "b", to: "c", text: "two" },
        { from: "c", to: "b", text: "three" },
        { from: "b", to: "a", text: "four" },
      ],
    };
    const stepState = () =>
      page.evaluate(() => {
        const edges = {};
        for (const e of document.querySelectorAll('#drawing [data-ds-item^="edge:"]')) {
          const key = e.getAttribute("data-ds-item");
          const full = parseFloat(e.style.opacity || "1") > 0.5;
          edges[key] = edges[key] === undefined ? full : edges[key] && full;
        }
        return {
          status: document.getElementById("step-status").textContent,
          previousDisabled: document.getElementById("previous").disabled,
          stepDisabled: document.getElementById("step").disabled,
          full: Object.keys(edges).filter((k) => edges[k]).sort(),
          faded: Object.keys(edges).filter((k) => !edges[k]).sort(),
        };
      });
    await page.fill("#source", JSON.stringify(STEPPED, null, 2));
    await page.waitForSelector("#stepper:not([hidden])", { timeout: 20000 });
    out.step.shown = await page.$eval("#stepper", (s) => !s.hidden);
    out.step.start = await stepState();
    await page.click("#step");
    await page.click("#step");
    out.step.twice = await stepState();
    await page.click("#previous");
    out.step.back = await stepState();
    await page.focus("#drawing");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowRight");
    out.step.arrowRight = await stepState();
    await page.keyboard.press("ArrowLeft");
    out.step.arrowLeft = await stepState();
    for (let n = 0; n < 2; n++) await page.click("#step");
    out.step.end = await stepState();
    // An arrow in the editor moves the caret, never the step.
    await page.focus("#source");
    await page.keyboard.press("ArrowLeft");
    out.step.editorArrow = (await stepState()).status;
    STEPPED.messages[0].text = "one, edited";
    await page.fill("#source", JSON.stringify(STEPPED, null, 2));
    await page.waitForFunction(() => /^Step 0 of/.test(document.getElementById("step-status").textContent), null, {
      timeout: 20000,
    });
    out.step.edited = await stepState();
    await page.click("#interactive");
    await page.waitForFunction(() => !document.querySelector("#drawing [data-ds-item]"));
    out.step.interactiveOffHidden = await page.$eval("#stepper", (s) => s.hidden);
    await page.click("#interactive");

    // Themes: a sheet theme draws its sheet; one that changes nothing says so;
    // the page follows the system's light or dark until Dark is pressed.
    out.theme = {};
    const status = () => page.$eval("#status", (s) => s.textContent);
    await page.fill("#source", JSON.stringify({ ...SEQUENCE, title: "Demo" }, null, 2));
    await page.selectOption("#theme", "wheel");
    await page.waitForFunction(() => /changes nothing/.test(document.getElementById("status").textContent), null, {
      timeout: 20000,
    });
    out.theme.unchanged = await status();
    await page.selectOption("#theme", "blueprint");
    await page.waitForFunction(() => document.querySelector("#drawing svg")?.outerHTML.includes("#0b2d52"), null, {
      timeout: 20000,
    });
    out.theme.sheetStatus = await status();
    await page.selectOption("#theme", "default");
    // The media change event lands a moment after emulateMedia resolves.
    const pageTheme = async () => {
      await page.waitForTimeout(200);
      return page.evaluate(() => document.documentElement.dataset.theme);
    };
    await page.emulateMedia({ colorScheme: "dark" });
    out.theme.systemDark = await pageTheme();
    await page.emulateMedia({ colorScheme: "light" });
    out.theme.systemLight = await pageTheme();
    await page.click("#dark");
    // Two real system changes: dark, then back to light, which must not undo the press.
    await page.emulateMedia({ colorScheme: "dark" });
    await page.emulateMedia({ colorScheme: "light" });
    out.theme.chosenDarkKept = await pageTheme();
    await page.click("#dark");

    // 4. A share URL reopens the same document, theme and view.
    const read = (p) =>
      p.evaluate(() => ({
        doc: JSON.parse(window.playground.getText()),
        theme: document.getElementById("theme").value,
        view: document.getElementById("view").getAttribute("aria-pressed") === "true" ? "text" : "svg",
      }));
    await page.fill("#source", JSON.stringify(SEQUENCE, null, 2));
    await page.selectOption("#theme", "blueprint");
    await page.click("#view");
    await page.waitForSelector("#drawing pre", { timeout: 20000 });
    await page.click("#share");
    await page.waitForFunction(() => location.hash.startsWith("#v1:"));
    const shared = page.url();
    out.share = { fragment: new URL(shared).hash, original: await read(page) };
    const reopened = await open(browser, shared);
    await settled(reopened);
    out.share.restored = await read(reopened);
    out.share.restoredDrawing = (await reopened.$("#drawing pre")) !== null;

    console.log(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
