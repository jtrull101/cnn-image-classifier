/** Verify the lifecycle and data of the template's Chart.js renderer. */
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
