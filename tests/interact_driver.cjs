// Drives docs/playground/interact.js in headless Chromium for tests/test_playground.py.
//
//   node interact_driver.cjs <base-url>
//
// Loads <base-url>/enhance.html (a chain a → b → c drawn with and without
// items), runs the scenarios below and prints one JSON object on stdout.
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
    const row = (out[key] ??= { lit: 0, faded: 0, plain: 0 });
    if (element.classList.contains("ds-highlight")) row.lit += 1;
    else if (element.style.opacity) row.faded += 1;
    else row.plain += 1;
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
      window.disposeTagged = enhance(document.getElementById("tagged"));
      window.disposePlain = enhance(document.getElementById("plain"));
    });
    const out = {};
    out.enhanced = await page.evaluate(state, "tagged");
    await page.hover('#tagged rect[data-ds-item="node:b"]', { force: true });
    out.hoverB = await page.evaluate(state, "tagged");
    await page.mouse.move(0, 0);
    out.afterLeave = await page.evaluate(state, "tagged");
    await page.focus('#tagged [data-ds-item="node:a"][tabindex]');
    out.focusA = await page.evaluate(state, "tagged");
    await page.evaluate(() => window.disposeTagged());
    out.disposed = await page.evaluate(state, "tagged");
    await page.hover("#plain rect", { force: true });
    out.plain = await page.evaluate(state, "plain");
    console.log(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
