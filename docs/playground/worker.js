// The Web Worker behind drawspec.js: boots Pyodide, installs the drawspec wheel,
// then answers each request by calling drawspec.browser.handle with one JSON
// string in and one out. It holds one request at a time; the loader queues.
//
// Messages in:  {type: "init", indexURL, wheelURL, fonttoolsURL}
//               {type: "request", id, json}
// Messages out: {type: "progress", stage} ... {type: "ready"} | {type: "failed", message}
//               {type: "response", id, json}

let handle = null;

async function install(pyodide, url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`could not fetch ${url}: HTTP ${response.status}`);
  // A pure-Python wheel is a zip of site-packages content.
  pyodide.unpackArchive(await response.arrayBuffer(), "wheel");
}

async function init({ indexURL, wheelURL, fonttoolsURL }) {
  const progress = (stage) => self.postMessage({ type: "progress", stage });
  progress("pyodide");
  const { loadPyodide } = await import(`${indexURL}pyodide.mjs`);
  const pyodide = await loadPyodide({ indexURL });
  progress("fonttools");
  if (fonttoolsURL) await install(pyodide, fonttoolsURL);
  else await pyodide.loadPackage("fonttools");
  progress("drawspec");
  await install(pyodide, wheelURL);
  pyodide.pyimport("importlib").invalidate_caches();
  handle = pyodide.pyimport("drawspec.browser").handle;
}

self.onmessage = async ({ data }) => {
  if (data.type === "init") {
    try {
      await init(data);
      self.postMessage({ type: "ready" });
    } catch (error) {
      self.postMessage({ type: "failed", message: String(error?.message ?? error) });
    }
  } else if (data.type === "request") {
    let json;
    try {
      json = handle(data.json);
    } catch (error) {
      // Only a bug in drawspec itself escapes handle(); surface it as data.
      const message = String(error?.message ?? error);
      json = JSON.stringify({
        error: { type: "InternalError", message, pointer: "", violations: [] },
        warnings: [],
      });
    }
    self.postMessage({ type: "response", id: data.id, json });
  }
};
