// drawspec in the browser: a small ES module that owns a Pyodide Web Worker.
//
//   const ds = await load();
//   const { svg, warnings } = await ds.render(doc, { theme, themeToml, items, profile, collapse });
//   const { text } = await ds.renderText(doc);
//
// `doc` is an object or JSON text. Every call resolves to one of
// {svg|text, warnings}, {error, warnings} (a refusal, with `pointer`) or
// {superseded: true}. Only a runtime or network failure rejects.
//
// Latest request wins, per load() instance: one request runs, at most one waits,
// and a waiting request replaced by a newer one resolves {superseded: true}.

export const PYODIDE_VERSION = "0.28.3";

const DEFAULTS = {
  indexURL: `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`,
  wheelURL: new URL("./drawspec.whl", import.meta.url).href, // built next to the page
  fonttoolsURL: null, // null: Pyodide's own fonttools via loadPackage
  workerURL: new URL("./worker.js", import.meta.url).href,
  onProgress: null, // (stage: "pyodide" | "fonttools" | "drawspec") => void
};

const absolute = (url) => new URL(url, globalThis.location?.href ?? import.meta.url).href;

export async function load(opts = {}) {
  const o = { ...DEFAULTS, ...opts };
  const worker = new Worker(absolute(o.workerURL), { type: "module" });

  await new Promise((resolve, reject) => {
    worker.onmessage = ({ data }) => {
      if (data.type === "progress") o.onProgress?.(data.stage);
      else if (data.type === "ready") resolve();
      else if (data.type === "failed") reject(new Error(data.message));
    };
    worker.onerror = (event) => reject(new Error(event.message || "the drawspec worker failed to start"));
    worker.postMessage({
      type: "init",
      indexURL: absolute(o.indexURL).replace(/\/?$/, "/"),
      wheelURL: absolute(o.wheelURL),
      fonttoolsURL: o.fonttoolsURL ? absolute(o.fonttoolsURL) : null,
    });
  }).catch((error) => {
    worker.terminate();
    throw error;
  });

  let nextId = 0;
  let inflight = null; // {id, resolve, reject}
  let queued = null; // {json, resolve, reject}
  let dead = null; // the error that ended this worker; later requests reject with it

  const start = (job) => {
    inflight = { id: ++nextId, resolve: job.resolve, reject: job.reject };
    worker.postMessage({ type: "request", id: inflight.id, json: job.json });
  };

  const fail = (error) => {
    dead = error;
    for (const job of [inflight, queued]) job?.reject(error);
    inflight = queued = null;
  };
  worker.onerror = (event) => fail(new Error(event.message || "the drawspec worker crashed"));
  worker.onmessage = ({ data }) => {
    if (data.type !== "response" || data.id !== inflight?.id) return;
    const { resolve } = inflight;
    inflight = null;
    if (queued) {
      const next = queued;
      queued = null;
      start(next);
    }
    resolve(JSON.parse(data.json));
  };

  const request = (body) =>
    new Promise((resolve, reject) => {
      if (dead) return reject(dead);
      const job = { json: JSON.stringify(body), resolve, reject };
      if (!inflight) return start(job);
      queued?.resolve({ superseded: true });
      queued = job;
    });

  const call = (output, document, { theme, themeToml, items, profile, collapse } = {}) =>
    request({
      document,
      output,
      theme: theme ?? null,
      theme_toml: themeToml ?? null,
      items: Boolean(items),
      profile: profile ?? "inline",
      collapse: collapse ?? [],
    });

  return {
    render: (doc, options) => call("svg", doc, options),
    renderText: (doc, options) => call("text", doc, options),
    terminate: () => {
      worker.terminate();
      fail(new Error("the drawspec worker was terminated"));
    },
  };
}
