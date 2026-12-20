import assert from "node:assert/strict";
import { test } from "node:test";
import { empty, reduce, submit as dispatch, uploads } from "./batch.mts";

const image = new File(["pixels"], "sensitive.jpg", { type: "image/jpeg" });
const other = new File(["other"], image.name, { type: "image/png" });
const add = { type: "add", files: [image, other] };
const submit = { type: "submit" };
const clear = { type: "clear" };
const remove = { type: "remove", index: 0 };
const ready = reduce(empty, add);
const pending = reduce(ready, submit);
const fail = { type: "fail", request: pending, reason: "timeout" };
const failed = reduce(pending, fail);
const prediction = {
  class_name: "cat",
  confidence: 0.75,
  model_name: "tiny",
  probabilities: { cat: 0.75, dog: 0.25 },
};
const response = {
  successful: 1,
  failed: 1,
  total: 2,
  results: [{ filename: "image-1", prediction }],
  errors: [{ filename: "image-0", error: "Bad input" }],
};
const finish = { type: "finish", request: pending, response };
const done = reduce(pending, finish);

test("duplicate local names stay private and mixed outcomes retain input order", async () => {
  assert.equal(pending.phase, "running");
  const staged = uploads(pending);
  assert.deepEqual(
    staged.map((file) => [file.name, file.type, file.size]),
    [
      ["image-0", "image/jpeg", 6],
      ["image-1", "image/png", 5],
    ],
  );
  assert.deepEqual(await Promise.all(staged.map((file) => file.text())), [
    "pixels",
    "other",
  ]);
  assert.equal(done.phase, "complete");
  assert.deepEqual(done.files, [image, other]);
  assert.deepEqual(done.outcomes, [
    { type: "error", message: "Bad input" },
    { type: "prediction", label: "cat", confidence: 0.75, model: "tiny" },
  ]);
});

for (const [state, ignored] of [
  [empty, [submit, remove, fail, finish]],
  [ready, [fail, finish]],
  [pending, [add, remove, submit, clear]],
  [failed, [fail, finish]],
  [done, [submit, add, remove, fail, finish]],
]) {
  for (const event of ignored) {
    test(
      state.phase + " with " + state.files.length + " ignores " + event.type,
      () => {
        assert.equal(reduce(state, event), state);
      },
    );
  }
}

for (const state of [ready, failed]) {
  test(
    state.phase +
      " edits, starts, and clears without changing previous selections",
    () => {
      const next = reduce(state, remove);
      assert.equal(next.phase, "editing");
      assert.equal(next.files.length, 1);
      assert.equal(next.files[0], other);
      assert.equal(reduce(next, remove), empty);
      assert.equal(reduce(state, { type: "remove", index: 2 }), state);
      assert.equal(reduce(state, { type: "remove", index: -1 }), state);
      const more = reduce(state, add);
      assert.equal(more.phase, "editing");
      assert.deepEqual(more.files, [image, other, image, other]);
      assert.equal(state.files.length, 2);
      assert.equal(reduce(state, submit).phase, "running");
      assert.equal(reduce(state, clear), empty);
    },
  );
}

test("timeout allows retry without accepting stale results or failures", () => {
  assert.equal(failed.phase, "failed");
  assert.equal(failed.reason, "timeout");
  const retry = reduce(failed, submit);
  assert.notEqual(retry, pending);
  assert.equal(reduce(retry, finish), retry);
  assert.equal(reduce(retry, fail), retry);
  assert.equal(
    reduce(retry, { ...fail, request: retry, reason: "network" }).reason,
    "network",
  );
  assert.deepEqual(reduce(retry, { ...finish, request: retry }), done);
  assert.equal(reduce(done, clear), empty);
});

test("capacity is atomic and selections are copied", () => {
  const files = Array(100).fill(image);
  const full = reduce(empty, { type: "add", files });
  files.push(other);
  assert.equal(full.files.length, 100);
  assert.equal(reduce(full, submit).phase, "running");
  assert.equal(reduce(full, add).reason, "capacity");
  const rejected = reduce(empty, { type: "add", files });
  assert.equal(rejected.phase, "failed");
  assert.equal(rejected.reason, "capacity");
  assert.equal(rejected.files.length, 0);
  assert.equal(reduce(rejected, submit), rejected);
  assert.equal(reduce(rejected, add).phase, "editing");
});

for (const [name, change] of Object.entries({
  missing: { results: [], successful: 0 },
  extra: { total: 3 },
  successes: { successful: 2 },
  failures: { failed: 0 },
  duplicate: { errors: [{ filename: "image-1", error: "Bad input" }] },
  foreign: { errors: [{ filename: "image-2", error: "Bad input" }] },
  unnamed: { results: [{ filename: null, prediction }] },
})) {
  test("reject inconsistent " + name + " response", () => {
    const invalid = reduce(pending, {
      ...finish,
      response: { ...response, ...change },
    });
    assert.equal(invalid.phase, "failed");
    assert.equal(invalid.reason, "response");
    assert.equal(invalid.files, pending.files);
  });
}

test("initial queue is editable with no selected files", () => {
  assert.deepEqual(empty, { phase: "editing", files: [] });
});

for (const [name, change] of Object.entries({
  total: {
    total: 3,
    successful: 2,
    results: [...response.results, ...response.results],
  },
  results: { results: [...response.results, ...response.results] },
  errors: { errors: [...response.errors, ...response.errors] },
  sum: { successful: 2, results: [...response.results, ...response.results] },
})) {
  test(
    "reject an extra result even if every upload is present and only " +
      name +
      " differs",
    () => {
      const invalid = reduce(pending, {
        ...finish,
        response: { ...response, ...change },
      });
      assert.equal(invalid.phase, "failed");
      assert.equal(invalid.reason, "response");
      assert.equal(invalid.files, pending.files);
    },
  );
}

for (const state of [empty, pending, done]) {
  test("does not post while " + state.phase, async () => {
    await dispatch(state, assert.fail, assert.fail);
  });
}

test("sends private uploads exactly once without history", async () => {
  const published = [];
  const calls = [];
  await dispatch(
    ready,
    (next) => published.push(next),
    async (...args) => {
      assert.deepEqual(published, [pending]);
      calls.push(args);
      return response;
    },
  );
  assert.deepEqual(published, [pending, done]);
  assert.equal(calls.length, 1);
  const [files, model, history] = calls[0];
  assert.deepEqual(
    files.map((file) => file.name),
    ["image-0", "image-1"],
  );
  assert.equal(model, undefined);
  assert.equal(history, false);
});

for (const [error, reason] of [
  [Object.assign(new Error(), { name: "TimeoutError" }), "timeout"],
  [new Error("untrusted detail"), "network"],
  [null, "network"],
]) {
  test(
    "transport failure " + String(error) + " restores the queue",
    async () => {
      const published = [];
      await dispatch(
        ready,
        (next) => published.push(next),
        async () => {
          throw error;
        },
      );
      assert.deepEqual(published, [
        pending,
        { phase: "failed", files: ready.files, reason },
      ]);
    },
  );
}
