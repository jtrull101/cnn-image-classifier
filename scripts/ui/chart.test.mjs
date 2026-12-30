/** Verify upload previews and the prediction chart directly from the templates. */
import { readFileSync } from "node:fs";
import { resolveObjectURL } from "node:buffer";
import training from "./build/training.mjs";
import inventory from "./build/inventory.mjs";
import dashboard from "./build/dashboard.mjs";
import selection, { loadSelection } from "./build/selection.mjs";
import models from "./build/models.mjs";
import comparison from "./build/comparison.mjs";
import assert from "node:assert/strict";
import test from "node:test";
import renderer from "./build/chart.mjs";

test("only replace a chart with a canvas and fresh scores", () => {
  const events = [];
  let canvas = null;
  let current;

  globalThis.document = {
    /** Resolve only the prediction chart. */
    getElementById(id) {
      assert.equal(id, "prob-chart");
      return canvas;
    },
  };
  globalThis.Chart = class Chart {
    /** Return the chart registered on this canvas. */
    static getChart(element) {
      assert.equal(element, canvas);
      return current;
    }

    /** Record the configuration passed to the browser chart. */
    constructor(element, config) {
      assert.equal(element, canvas);
      this.config = config;
      current = this;
      events.push("render");
    }

    /** Release the registered instance before the next render. */
    destroy() {
      assert.equal(current, this);
      current = undefined;
      events.push("destroy");
    }
  };

  const page = {
    ...renderer,
    result: { class_name: "A" },
    sortedProbs: () => [["A", 1]],
  };
  page.renderChart();
  canvas = {};
  const empty = { ...page, result: null };
  empty.renderChart();
  assert.deepEqual(events, []);

  page.renderChart();
  const next = {
    ...page,
    result: { class_name: "B" },
    sortedProbs: () => [["B", 0.751234], ["A", 0.248766]],
  };
  next.renderChart();
  assert.deepEqual(events, ["render", "destroy", "render"]);
  const { config } = current;
  const { callback } = config.options.scales.y.ticks;
  assert.equal(callback(15), "15%");
  assert.deepEqual(config, {
    type: "bar",
    data: {
      labels: ["B", "A"],
      datasets: [{
        label: "Probability (%)",
        data: [75.12, 24.88],
        backgroundColor: ["rgba(124, 58, 237, 0.8)", "rgba(59, 130, 246, 0.6)"],
        borderRadius: 6,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: { y: { beginAtZero: true, max: 100, ticks: { callback } } },
    },
  });
});

test("only the selected file can supply a preview, even with identical names", async () => {
  const reads = new Map();
  globalThis.window = {
    utils: {
      isValidImageFile: file => file.type === "image/png",
      isValidFileSize: file => file.size <= 10,
      formatBytes: size => size + " bytes",
      createImagePreview: file => new Promise(resolve => reads.set(file, resolve)),
    },
  };
  const state = { ...renderer, previewUrl: "old", result: {}, error: "old" };
  const first = { name: "shared.png", type: "image/png", size: 5 };
  const second = { ...first };
  state.setFile(first);
  assert.equal(state.previewUrl, null);
  assert.equal(state.fileName, first.name);
  assert.equal(state.result, null);
  assert.equal(state.error, null);
  state.setFile(second);
  assert.equal(state.file, second);
  reads.get(second)("current");
  await Promise.resolve();
  reads.get(first)("stale");
  await Promise.resolve();
  assert.equal(state.previewUrl, "current");
  for (const [file, message] of [
    [{ ...first, type: "text/plain" }, "Invalid file type: shared.png. Please upload an image."],
    [{ ...first, size: 11 }, "File too large: 11 bytes. Maximum is 10 MB."],
  ]) {
    state.setFile(file);
    assert.equal(state.error, message);
    assert.equal(state.file, second);
    assert.equal(state.previewUrl, "current");
    assert.equal(reads.size, 2);
  }
  state.setFile(first);
  state.file = null;
  reads.get(first)("cleared");
  await Promise.resolve();
  assert.equal(state.previewUrl, null);
});

test("only the current comparison blob remains readable", async context => {
  const revoke = context.mock.method(URL, "revokeObjectURL");
  const fileInput = { value: "scan.png" };
  const state = { ...comparison, $refs: { fileInput }, previewUrl: null };
  const replacements = 100;
  for (let index = 0; index < replacements; index++) {
    const previous = state.previewUrl;
    const file = new File([String(index)], "scan.png");
    state.results = {};
    state.error = "previous";
    state.setFile(file);
    assert.equal(state.selectedFile, file);
    assert.equal(state.results, null);
    assert.equal(state.error, null);
    assert.equal(revoke.mock.callCount(), index);
    if (previous) assert.equal(resolveObjectURL(previous), undefined);
    assert.equal(await resolveObjectURL(state.previewUrl).text(), String(index));
  }
  const last = state.previewUrl;
  const selected = state.selectedFile;
  assert.throws(() => state.setFile({}), TypeError);
  assert.equal(state.selectedFile, selected);
  assert.equal(state.previewUrl, last);
  assert.ok(resolveObjectURL(last));
  state.clearFile();
  assert.equal(fileInput.value, "");
  assert.equal(state.selectedFile, null);
  assert.equal(state.previewUrl, null);
  assert.equal(resolveObjectURL(last), undefined);
  state.clearFile();
  assert.equal(revoke.mock.callCount(), replacements);
});

test("read failures only reset the current selection", async () => {
  const reads = new Map();
  globalThis.window = {
    utils: {
      isValidImageFile: () => true,
      isValidFileSize: () => true,
      createImagePreview: file => new Promise((resolve, reject) => reads.set(file, reject)),
    },
  };
  const first = { name: "private.png" };
  const second = { ...first };
  const fileInput = { value: second.name, dataset: { readError: "Read failed" } };
  const state = { ...renderer, $refs: { fileInput }, resultModel: "old", progress: 45 };
  state.setFile(first);
  state.setFile(second);
  reads.get(first)(new Error("private"));
  await Promise.resolve();
  assert.equal(state.file, second);
  assert.equal(fileInput.value, second.name);
  assert.equal(state.error, null);
  reads.get(second)(new Error("private"));
  await Promise.resolve();
  assert.equal(state.error, "Read failed");
  assert.equal(state.file, null);
  assert.equal(state.fileName, "");
  assert.equal(state.previewUrl, null);
  assert.equal(state.progress, 0);
  assert.equal(state.resultModel, null);
  assert.equal(fileInput.value, "");
});

test("selection changes clear the outcome and preserve the upload", async () => {
  const upload = new File(["image"], "scan.png");
  const previewUrl = "blob:scan";
  const watchers = new Map();
  const state = {
    ...comparison,
    selectedFile: upload,
    previewUrl,
    /** Simulate the initial model inventory arriving asynchronously. */
    async loadModels() {
      await Promise.resolve();
      assert.equal(watchers.size, 0);
      this.selectedModels = ["first", "second"];
    },
    /** Capture the Alpine subscription installed after initial selection. */
    $watch(property, handler) {
      watchers.set(property, handler);
    },
  };
  await state.init();
  assert.deepEqual(state.selectedModels, ["first", "second"]);
  const changed = watchers.get("selectedModels");
  const scores = { predictions: {} };
  state.results = scores;
  changed(["second", "first"], state.selectedModels);
  assert.equal(state.results, scores);
  for (const selection of [["first", "third"], ["second"], ["first"], [], ["first", "second"]]) {
    state.results = { predictions: {} };
    state.error = "Offline";
    const previous = state.selectedModels;
    state.selectedModels = selection;
    changed(selection, previous);
    assert.equal(state.results, null);
    assert.equal(state.error, null);
    assert.equal(state.selectedFile, upload);
    assert.equal(state.previewUrl, previewUrl);
    assert.equal(state.selectedModels, selection);
  }
});

for (const [scenario, terminal] of [
  ["end", null], ["absent", undefined], ["blank", " "], ["cycle", "a+/="],
]) {
  test(`comparison inventory: ${scenario}`, async () => {
    const state = { ...comparison, availableModels: [], selectedModels: [] };
    const urls = [];
    const cursors = ["a+/=", "second", terminal];
    globalThis.window = { utils: { api: { ...inventory,
      /** Return one model per page, with a bounded request count even under mutation. */
      async get(url) {
        urls.push(url);
        if (urls.length > cursors.length) throw new Error("unexpected request");
        assert.equal(state.inventoryState, "loading");
        assert.deepEqual(state.availableModels, []);
        return { models: [{ name: String(urls.length) }], next_cursor: cursors[urls.length - 1] };
      },
    } } };
    await state.loadModels();
    assert.deepEqual(urls, ["/api/v1/models", "/api/v1/models?cursor=a%2B%2F%3D", "/api/v1/models?cursor=second"]);
    const names = terminal == null ? ["1", "2", "3"] : [];
    assert.equal(state.inventoryState, terminal == null ? "ready" : "failed");
    assert.deepEqual(state.selectedModels, names);
    assert.deepEqual(state.availableModels, names.map(name => ({ name })));
  });
}

test("sustained comparison paging makes one request per page", async () => {
  const pages = 100;
  const reads = 50;
  const budgetMs = 1000;
  let requests = 0;
  globalThis.window = { utils: { api: { ...inventory,
    /** Serve deterministic cursor chains without network latency. */
    async get(url) {
      requests++;
      if (requests > pages * reads) throw new Error("unexpected request");
      const index = Number(new URL(url, "https://example.test").searchParams.get("cursor"));
      return {
        models: [{ name: String(index) }],
        next_cursor: index + 1 < pages ? String(index + 1) : null,
      };
    },
  } } };
  const durations = [];
  for (let read = 0; read < reads; read++) {
    const state = { ...comparison };
    const start = performance.now();
    await state.loadModels();
    durations.push(performance.now() - start);
    assert.equal(state.inventoryState, "ready");
    assert.equal(state.selectedModels.length, pages);
    assert.equal(state.selectedModels.at(-1), String(pages - 1));
  }
  assert.equal(requests, pages * reads);
  assert.ok(Math.max(...durations) < budgetMs);
});

test("inventory keeps the first active name when a later page differs", async () => {
  const pages = [
    { current_model: "last", models: [{ name: "first" }], next_cursor: "next" },
    { current_model: "first", models: [{ name: "last" }] },
  ];
  const api = { ...inventory, get: async () => pages.shift() };
  assert.deepEqual(await api.modelInventory(), {
    current_model: "last",
    models: [{ name: "first" }, { name: "last" }],
  });
});

test("dataset inventory retains its root and all item counts", async () => {
  const first = { name: "a", num_items: 2 };
  const last = { name: "z", num_items: 3 };
  const pages = new Map([
    ["/api/v1/datasets", { datasets: [first], datasets_dir: "/data", next_cursor: "a/+" }],
    ["/api/v1/datasets?cursor=a%2F%2B", { datasets: [last], next_cursor: null }],
  ]);
  const api = { ...inventory, get: async url => pages.get(url) };
  assert.deepEqual(await api.datasetInventory(), { datasets: [first, last], datasets_dir: "/data" });
});

/** Exercise the training page with an isolated stream recorder. */
function trainingState() {
  const opened = [];
  globalThis.EventSource = class Subscription {
    /** Retain the exact endpoint and close count for each attempt. */
    constructor(url) {
      this.url = url;
      this.closed = 0;
      opened.push(this);
    }

    /** Count even redundant close calls. */
    close() { this.closed++; }

    /** Deliver a snapshot even after close to exercise stale callbacks. */
    send(status, extra = {}) {
      this.onmessage({ data: JSON.stringify({ job_id: "a/b", status, ...extra }) });
    }
  };
  const allJobs = [{ job_id: "a/b" }, { job_id: "other" }];
  return Object.assign(Object.create(training), {
    opened, jobs: allJobs, currentJob: null, stream: null, interruptedJob: null, submitting: false,
  });
}

for (const terminal of ["completed", "failed", "cancelled"]) {
  test(`training resumes the selected job through ${terminal}`, () => {
    const state = trainingState();
    assert.equal(state.isTraining, false);
    state.submitting = true;
    assert.equal(state.isTraining, true);
    state.submitting = false;
    state.selectJob("a/b");
    const [first] = state.opened;
    assert.equal(first.url, "/api/v1/training/jobs/a%2Fb/events");
    assert.equal(state.isTraining, true);
    first.send("queued");
    assert.equal(state.currentJob.status, "queued");
    first.send("running");
    assert.equal(state.currentJob.status, "running");
    assert.equal(state.jobs[0].status, "running");
    assert.deepEqual(state.jobs[1], { job_id: "other" });
    first.onerror();
    assert.equal(first.closed, 1);
    assert.equal(state.stream, null);
    assert.equal(state.interruptedJob, "a/b");
    assert.equal(state.isTraining, true);
    state.selectJob(state.interruptedJob);
    assert.equal(state.currentJob.status, "running");
    assert.equal(state.interruptedJob, null);
    first.send("failed");
    first.onerror();
    assert.equal(first.closed, 1);
    assert.equal(state.currentJob.status, "running");
    assert.equal(state.stream, state.opened[1]);
    state.stream.send(terminal);
    assert.equal(state.opened[1].closed, 1);
    assert.equal(state.jobs[0].status, terminal);
    assert.equal(state.currentJob.status, terminal);
    assert.equal(state.stream, null);
    assert.equal(state.isTraining, false);
    state.destroy();
  });
}

for (const data of ["{", "null", '{"job_id":"other","status":"failed"}', '{"job_id":"a/b","status":"unknown"}']) {
  test(`retain the previous training snapshot after ${data}`, () => {
    const state = trainingState();
    state.selectJob("a/b");
    state.stream.send("running");
    state.stream.onmessage({ data });
    assert.equal(state.interruptedJob, "a/b");
    assert.equal(state.stream, null);
    assert.equal(state.currentJob.status, "running");
    assert.equal(state.opened[0].closed, 1);
  });
}

test("training releases each replaced subscription under sustained updates", () => {
  const state = trainingState();
  const updates = 5000;
  const budgetMs = 1000;
  const start = performance.now();
  for (let sequence = 0; sequence < updates; sequence++) {
    const job_id = sequence % 2 ? "a/b" : "other";
    state.selectJob(job_id);
    assert.equal(state.currentJob, null);
    state.stream.send("running", { job_id, sequence });
    assert.equal(state.currentJob.sequence, sequence);
  }
  assert.ok(performance.now() - start < budgetMs);
  state.destroy();
  assert.equal(state.stream, null);
  assert.ok(state.opened.every(stream => stream.closed === 1));
});

for (const status of ["completed", "failed", "cancelled"]) {
  test(`stale recent jobs preserve ${status} and accept unrelated changes`, () => {
    const state = trainingState();
    const latest = { job_id: "a/b", status };
    const previous = { job_id: "previous", status };
    const newer = { job_id: "other", status: "running" };
    state.mergeJobs([previous, { job_id: "other", status: "queued" }]);
    state.currentJob = latest;
    state.mergeJobs([{ job_id: "a/b", status: "queued" }, { job_id: "previous" }, newer]);
    assert.deepEqual(state.jobs, [latest, previous, newer]);
  });
}

for (const active of [false, true]) {
  test(`late training response after teardown with active stream ${active}`, async () => {
    const state = trainingState();
    state.submitting = true;
    if (active) state.selectJob("other");
    const pending = Promise.resolve("a/b").then(jobId => state.selectJob(jobId));
    state.destroy();
    await pending;
    assert.equal(state.opened.length, Number(active));
    assert.equal(state.stream, null);
    if (active) assert.equal(state.opened[0].closed, 1);
  });
}

test("dismiss interrupted updates without cancelling or losing a later stream", () => {
  const state = trainingState();
  state.selectJob("a/b");
  const [first] = state.opened;
  first.send("running");
  state.dismissInterruption();
  assert.equal(state.currentJob.status, "running");
  first.onerror();
  state.selectJob(state.interruptedJob);
  const retry = state.stream;
  retry.onerror();
  state.dismissInterruption();
  assert.equal(state.interruptedJob, null);
  assert.equal(state.currentJob, null);
  assert.equal(state.isTraining, false);
  assert.equal(state.opened.length, 2);
  state.selectJob("other");
  retry.send("completed");
  first.onerror();
  assert.equal(state.interruptedJob, null);
  assert.equal(state.currentJob, null);
  assert.equal(state.stream, state.opened[2]);
});

test("repeated interruptions release every stream within the update budget", () => {
  const cycles = 5000;
  const budgetMs = 1000;
  const state = trainingState();
  const start = performance.now();
  for (let index = 0; index < cycles; index++) {
    state.selectJob("a/b");
    const stream = state.stream;
    stream.send("running");
    stream.onerror();
    state.dismissInterruption();
    state.mergeJobs([{ job_id: "a/b", status: "completed" }]);
    stream.send("completed");
    assert.equal(state.isTraining, false);
    assert.equal(state.currentJob, null);
    assert.equal(stream.closed, 1);
  }
  assert.equal(state.opened.length, cycles);
  assert.ok(performance.now() - start < budgetMs);
});

for (const status of ["completed", "failed", "cancelled"]) {
  test(`refresh resolves a disconnected job on ${status} only for the same selection`, () => {
    const state = trainingState();
    state.selectJob("a/b");
    state.stream.send("running");
    state.stream.onerror();
    const final = { job_id: "a/b", status };
    const other = { job_id: "other", status };
    for (const rows of [[], [other], [{ job_id: "a/b", status: "running" }]]) {
      state.mergeJobs(rows);
      assert.equal(state.currentJob.status, "running");
      assert.equal(state.interruptedJob, "a/b");
    }
    state.mergeJobs([other, final]);
    assert.equal(state.currentJob, final);
    assert.equal(state.interruptedJob, null);
    assert.equal(state.isTraining, false);
    state.selectJob("other");
    state.mergeJobs([final, other]);
    assert.equal(state.currentJob, null);
    assert.equal(state.isTraining, true);
    state.stream.onerror();
    state.dismissInterruption();
    state.mergeJobs([other]);
    assert.equal(state.currentJob, null);
    assert.equal(state.isTraining, false);
  });
}

for (const [alias, segment] of [
  ["brain", "brain"],
  ["brain#2", "brain%232"],
  ["brain?2", "brain%3F2"],
  ["brain%232", "brain%25232"],
  ["café scan", "caf%C3%A9%20scan"],
]) {
  test(`model path preserves ${alias} as one segment`, () => {
    assert.equal(inventory.modelPath(alias), `/api/v1/models/${segment}`);
  });
}

for (const [scenario, current, refused] of [
  ["active", "middle", false],
  ["inactive", "zulu", false],
  ["refused", "middle", true],
]) {
  test(`model unload: ${scenario}`, async () => {
    const events = [];
    const state = {
      ...models,
      models: ["alpha", "middle", "zulu"].map(name => ({ name })),
      currentModel: current,
      confirmUnloadName: "middle",
      /** Record the state visible until the server reports the next active name. */
      async fetchModels() {
        events.push(["refresh", this.currentModel, this.unloading]);
        this.currentModel = "zulu";
      },
    };
    globalThis.window = {
      utils: { api: { ...inventory,
        /** Capture dispatch before the API responds. */
        async delete(path) {
          events.push([path, state.confirmUnloadName, state.unloading]);
          if (refused) throw new Error("unavailable");
        },
      } },
      /** Capture user-visible outcomes. */
      showToast(message, kind) { events.push([message, kind]); },
    };
    globalThis.Alpine = {
      /** Record the selected global store and model. */
      store(key) { return { setActiveModel: name => events.push([key, name]) }; },
    };
    try {
      await state.unloadModel("middle");
      assert.deepEqual(events, [
        ["/api/v1/models/middle", null, "middle"],
        ...(scenario === "active" ? [["app", null], ["refresh", null, "middle"]] : []),
        refused ? ["Failed to unload middle", "error"] : ["Unloaded: middle", "success"],
      ]);
      assert.equal(state.unloading, null);
      assert.equal(state.currentModel, refused ? current : "zulu");
      assert.deepEqual(state.models.map(m => m.name), refused ? ["alpha", "middle", "zulu"] : ["alpha", "zulu"]);
    } finally {
      delete globalThis.Alpine;
      delete globalThis.window;
    }
  });
}

for (const [scenario, changes, expected] of [
  ["initial inventory", [], "middle"],
  ["explicit selection", ["zulu"], "zulu"],
  ["empty registry", [null], null],
  ["unload then refresh", [null, "alpha"], "alpha"],
]) {
  test(`model startup: ${scenario}`, () => {
    const state = { ...selection };
    assert.equal(state.activeModel, null);
    for (const name of changes) state.setActiveModel(name);
    state.setInitialModel("middle");
    assert.equal(state.activeModel, expected);
  });
}

for (const [scenario, ok, available, explicit, expected] of [
  ["initial response", true, true, undefined, "middle"],
  ["new selection", true, true, "zulu", "zulu"],
  ["cleared selection", true, true, null, null],
  ["failed request", false, true, undefined, null],
  ["Alpine unavailable", true, false, undefined, null],
]) {
  test(`startup inventory: ${scenario}`, async () => {
    const events = [];
    const state = { ...selection };
    const alpine = {
      /** Record which store receives the inventory. */
      store(key) {
        events.push(key);
        return state;
      },
    };
    /** Return the startup snapshot after the caller has a chance to change selection. */
    async function fetch(url) {
      events.push(url);
      return {
        ok,
        /** Detect decoding of failed responses. */
        json() {
          events.push("json");
          return { current_model: "middle" };
        },
      };
    }
    const startup = loadSelection(fetch, alpine, { Alpine: available });
    if (explicit !== undefined) state.setActiveModel(explicit);
    await startup;
    assert.equal(state.activeModel, expected);
    assert.deepEqual(events, [
      "/api/v1/models",
      ...(ok ? ["json"] : []),
      ...(ok && available ? ["app"] : []),
    ]);
  });
}

test("startup inventory: network failure leaves selection untouched", async () => {
  const state = { ...selection };
  const alpine = { store: () => state };
  state.setActiveModel("zulu");
  await loadSelection(() => Promise.reject(new Error("offline")), alpine, { Alpine: alpine });
  assert.equal(state.activeModel, "zulu");
});

test("page results retain only the five latest successes without mutating older lists", () => {
  const state = { ...dashboard };
  assert.deepEqual(state.recentPredictions, []);
  for (let index = 0; index < 100; index++) {
    const before = state.recentPredictions;
    const snapshot = [...before];
    const result = { model_name: String(index), class_name: "same" };
    state.setPrediction(result);
    assert.equal(state.currentPrediction, result);
    assert.deepEqual(before, snapshot);
    assert.deepEqual(state.recentPredictions, [result, ...snapshot].slice(0, 5));
  }
});

test("the dashboard never swaps shared history JSON into HTML", () => {
  const template = new URL("./build/dashboard.txt", import.meta.url);
  assert.doesNotMatch(readFileSync(template, "utf8"), /hx-get="\/api\/v1\/history/);
});

for (const [phase, isProcessing, allowed] of [
  ["ready", false, true],
  ["submitting", true, false],
]) {
  test(`dashboard file changes while ${phase}: ${allowed}`, () => {
    const state = Object.create(dashboard);
    state.isProcessing = isProcessing;
    assert.equal(state.canChangeFile, allowed);
  });
}
