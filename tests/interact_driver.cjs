// Drives docs/playground/interact.js in headless Chromium for tests/test_playground.py.
//
//   node interact_driver.cjs <base-url>
//
// Loads <base-url>/enhance.html (a chain a → b → c drawn with and without
// items, and a chain a → … → e to step through), runs the scenarios below and
// prints one JSON object on stdout.
// Exit 3: Playwright or Chromium is unavailable.

let chromium;
try {
  ({ chromium } = require("playwright"));
} catch (error) {
  console.error(`playwright is not installed: ${error.message}`);
  process.exit(3);
}

// Runs in the page: what each item's elements look like now.
function state(id) {
  const svg = document.getElementById(id);
  const out = {};
  for (const element of svg.querySelectorAll("rect, path, text, polygon")) {
    const key = element.getAttribute("data-ds-item") || "(none)";
    const row = (out[key] ??= { lit: 0, faded: 0, plain: 0, wrong: 0 });
    // Counted apart: an element that is both lit and faded shows in both.
    // Faded means 0.18 of its own starting opacity; any other change is wrong.
    const lit = element.classList.contains("ds-highlight");
    const start = window.baseline.get(element) ?? "";
    const now = element.style.opacity;
    const faded = Math.abs(parseFloat(now) - (start === "" ? 1 : parseFloat(start)) * 0.18) < 1e-6;
    row.lit += lit;
    row.faded += faded;
    row.plain += !lit && !faded;
    row.wrong += !faded && now !== start;
  }
  out.tabStops = svg.querySelectorAll("[tabindex]").length;
  return out;
}

(async () => {
  let browser;
  try {
    browser = await chromium.launch();
  } catch (error) {
    console.error(`chromium would not launch: ${error.message}`);
    process.exit(3);
  }
  try {
    const page = await browser.newPage();
    page.on("pageerror", (error) => console.error(`pageerror: ${error.message}`));
    await page.goto(`${process.argv[2]}/enhance.html`);
    await page.evaluate(async () => {
      const { enhance } = await import("./interact.js");
      // One element starts half transparent: fading must scale it, not reset it.
      document.querySelector('#tagged text[data-ds-item="node:c"]').style.opacity = "0.5";
      window.baseline = new Map(
        [...document.querySelectorAll("svg *")].map((e) => [e, e.style.opacity]),
      );
      window.disposeTagged = enhance(document.getElementById("tagged"));
      window.disposePlain = enhance(document.getElementById("plain"));
      enhance(document.getElementById("family"));
      enhance(document.getElementById("timeline"));
    });
    const out = {};
    // `data-ds-with`: a span lights the entries it covers, and an entry its spans.
    await page.focus('#timeline [data-ds-item="span:0"]');
    out.timelineSpan = await page.evaluate(state, "timeline");
    await page.focus('#timeline [data-ds-item="item:a"]');
    out.timelineEntry = await page.evaluate(state, "timeline");
    // A stroke with `data-ds-also` lights for every node it names.
    await page.focus('#family [data-ds-item="node:kid"]');
    out.familyKid = await page.evaluate(state, "family");
    await page.focus('#family [data-ds-item="node:dad"]');
    out.familyDad = await page.evaluate(state, "family");
    await page.evaluate(() => document.activeElement.blur());
    out.enhanced = await page.evaluate(state, "tagged");
    await page.hover('#tagged rect[data-ds-item="node:b"]', { force: true });
    out.hoverB = await page.evaluate(state, "tagged");
    await page.mouse.move(0, 0);
    out.afterLeave = await page.evaluate(state, "tagged");
    await page.focus('#tagged [data-ds-item="node:a"][tabindex]');
    out.focusA = await page.evaluate(state, "tagged");
    await page.hover('#tagged rect[data-ds-item="node:c"]', { force: true });
    out.hoverCWhileFocused = await page.evaluate(state, "tagged");
    await page.mouse.move(0, 0);
    out.focusAfterLeave = await page.evaluate(state, "tagged");
    await page.evaluate(() => window.disposeTagged());
    out.disposed = await page.evaluate(state, "tagged");
    await page.hover("#plain rect", { force: true });
    out.plain = await page.evaluate(state, "plain");

    // Stepping through a → … → e. Each snapshot carries the handle's step and,
    // for a method call, what it returned.
    await page.evaluate(async (source) => {
      const { enhance } = await import("./interact.js");
      window.state = new Function(`return (${source})`)();
      window.stepper = enhance(document.getElementById("steps"), { step: true });
      const off = enhance(document.getElementById("tagged"));
      window.stepOff = { isFunction: typeof off === "function", next: typeof off.next };
      off();
      const none = enhance(document.getElementById("plain"), { step: true });
      window.stepPlain = { steps: none.steps, next: none.next(), step: none.step };
      none();
      // A timeline has no edges: it steps through its entries in drawn order.
      const entries = enhance(document.getElementById("tsteps"), { step: true });
      entries.next();
      entries.next();
      window.entrySteps = { steps: entries.steps, step: entries.step, ...window.state("tsteps") };
    }, state.toString());
    out.entrySteps = await page.evaluate(() => window.entrySteps);
    const call = (method) =>
      page.evaluate((m) => {
        const returned = m === null ? undefined : window.stepper[m]();
        return { returned, step: window.stepper.step, ...window.state("steps") };
      }, method);
    out.stepSteps = await page.evaluate(() => window.stepper.steps);
    out.stepStart = await call(null);
    out.stepForward = [];
    for (let k = 1; k <= 5; k++) out.stepForward.push(await call("next"));
    await page.hover('#steps rect[data-ds-item="node:a"]', { force: true });
    out.stepHoverSuspended = await call(null);
    await page.mouse.move(0, 0);
    out.stepBack = [await call("previous"), await call("previous")];
    out.stepReset = await call("reset");
    out.stepPreviousAtZero = await call("previous");
    await page.hover('#steps rect[data-ds-item="node:e"]', { force: true });
    out.stepHoverAtZero = await call(null);
    await page.mouse.move(0, 0);
    await call("next");
    await call("next");
    await page.evaluate(() => window.stepper());
    out.stepDisposed = await call(null);
    out.stepOff = await page.evaluate(() => window.stepOff);
    out.stepPlain = await page.evaluate(() => window.stepPlain);
    console.log(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
