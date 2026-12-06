// Drives the playground loader in headless Chromium for tests/test_playground.py.
//
//   node playground_driver.cjs <base-url>
//
// Loads <base-url>/loader.html, runs every scenario below in the page and prints
// one JSON object {scenario: result} on stdout. Exit 3: Playwright or Chromium
// is unavailable (the test skips, or fails under DRAWSPEC_REQUIRE_BROWSER=1).

let chromium;
try {
  ({ chromium } = require("playwright"));
} catch (error) {
  console.error(`playwright is not installed: ${error.message}`);
  process.exit(3);
}

const FLOW = {
  version: 1,
  kind: "flow",
  nodes: [
    { id: "a", text: "Start" },
    { id: "b", text: "End" },
  ],
  edges: [{ from: "a", to: "b" }],
};

// Runs in the page. `ds` is the loaded instance.
async function scenarios({ flow }) {
  const out = {};
  out.render = await ds.render(flow);
  out.renderString = await ds.render(JSON.stringify(flow));
  out.refusal = await ds.render({ ...flow, edges: [{ from: "a", to: "nowhere" }] });
  out.malformed = await ds.render("{not json");
  out.text = await ds.renderText({
    version: 1,
    kind: "sequence",
    participants: [
      { id: "a", text: "A" },
      { id: "b", text: "B" },
    ],
    messages: [{ from: "a", to: "b", text: "hi" }],
  });
  // r1 runs, r2 waits and is replaced by r3, which runs after r1.
  const [first, replaced, last] = await Promise.all([ds.render(flow), ds.render(flow), ds.render(flow)]);
  out.superseded = { first, replaced, last };
  out.afterBurst = await ds.render(flow);
  // After terminate(), a request rejects at once instead of hanging.
  const { load: loadAgain } = await import("./drawspec.js");
  const short = await loadAgain(window.dsConfig);
  short.terminate();
  out.afterTerminate = await short.render(flow).then(
    () => "resolved",
    (error) => String(error.message),
  );
  // The client-side fallback: two fences drawn, one refused, other code left alone.
  const page = document.createElement("main");
  const fence = (cls, text) => {
    const pre = document.createElement("pre");
    const code = document.createElement("code");
    code.className = cls;
    code.textContent = text;
    pre.append(code);
    page.append(pre);
  };
  fence("language-drawspec", JSON.stringify(flow));
  fence("language-drawspec", JSON.stringify({ ...flow, edges: [{ from: "a", to: "nowhere" }] }));
  fence("language-python", "print(1)");
  const plain = document.createElement("pre");
  plain.className = "drawspec";
  plain.textContent = JSON.stringify(flow);
  page.append(plain);
  document.body.append(page);
  const { renderFences } = await import("./fences.js");
  const counts = await renderFences({ root: page, ds, items: true });
  const expected = document.createElement("div");
  expected.innerHTML = (await ds.render(flow, { items: true })).svg;
  out.fences = {
    counts,
    drawings: [...page.querySelectorAll("div.drawspec > svg")].length,
    tagged: page.querySelectorAll("div.drawspec [data-ds-item]").length > 0,
    sameAsRender: page.querySelector("div.drawspec").innerHTML === expected.innerHTML,
    refusedNote: page.querySelector("p.drawspec-error")?.textContent ?? null,
    python: page.querySelector("code.language-python")?.textContent ?? null,
  };
  // A runtime failure (here, a wheel that is not there) is the one thing that rejects.
  const { load } = await import("./drawspec.js");
  out.missingWheel = await load({ ...window.dsConfig, wheelURL: "./missing.whl" }).then(
    () => "resolved",
    (error) => String(error.message),
  );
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
    await page.goto(`${process.argv[2]}/loader.html`);
    await page.waitForFunction("window.dsReady !== undefined", null, { timeout: 120000 });
    const failure = await page.evaluate("window.dsReady.error ?? null");
    const results = failure
      ? { loadError: failure }
      : await page.evaluate(scenarios, { flow: FLOW });
    console.log(JSON.stringify(results));
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
