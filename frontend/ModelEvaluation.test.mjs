import assert from "node:assert/strict";
import test from "node:test";
import { createModelEvaluationComponent, fetchCanonicalMetrics, METRICS_ENDPOINT } from "./ModelEvaluation.mjs";

function harness() {
  let state;
  let effect;
  const React = {
    createElement(type, props, ...children) {
      return { type, props: props ?? {}, children };
    },
    useState(initial) {
      if (state === undefined) state = initial;
      return [state, (next) => { state = next; }];
    },
    useEffect(callback) { effect = callback; },
  };
  return { React, render: (Component) => Component(), runEffect: () => effect() };
}

function textOf(node) {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (Array.isArray(node)) return node.map(textOf).join(" ");
  if (typeof node !== "object") return String(node);
  return `${textOf(node.props?.children)} ${node.children.map(textOf).join(" ")}`;
}

function findByKey(node, key) {
  if (!node || typeof node !== "object") return undefined;
  if (node.props?.key === key) return node;
  for (const child of node.children ?? []) {
    const found = findByKey(child, key);
    if (found) return found;
  }
  return undefined;
}

function descendantsOfType(node, type, found = []) {
  if (!node || typeof node !== "object") return found;
  if (node.type === type) found.push(node);
  for (const child of node.children ?? []) descendantsOfType(child, type, found);
  return found;
}

const fixture = {
  generator: { version: "0.10.0" },
  experiments: {
    E1_v2: { cross_author_stress: { macro_f1: 0.8, support: 100 }, synthetic_test: {
      source: "synthetic", model: "LinearSVC", threshold: 0.4,
      dataset_version: "0.10.0", split_sha256: "abc123", test_n: 20, heavy_noise_n: 8,
      standard_test: {
        support: [10, 10], precision: [0.9, 1], recall: [1, 0.9], f1: [0.95, 0.95],
        macro_f1: 0.95, confusion_matrix: [[10, 0], [1, 9]],
      },
      heavy_noise_test: {
        support: [4, 4], precision: [0.8, 1], recall: [1, 0.75], f1: [0.89, 0.86],
        macro_f1: 0.875, confusion_matrix: [[4, 0], [1, 3]],
      },
    } },
    E2_v2: { cross_author_stress: { merchant_norm: { f1: 0.7, support: 60 } }, synthetic_test: {
      source: "synthetic", dataset_version: "0.10.0", split_sha256: "abc123",
      standard: { amount_paise: { support: 10, absent_by_design: 0, precision: 1, recall: 0.9, f1: 0.95, correct: 9, missed: 1, false_positive: 0 } },
      heavy_noise: { amount_paise: { support: 4, precision: 1, recall: 0.75, f1: 0.86, correct: 3, missed: 1, false_positive: 0 } },
    } },
    E3: null, E4: null, E5: null, E6: null, E7: null,
  },
};

test("component fetches canonical metrics and renders standard/heavy E1/E2 evidence", async () => {
  let request;
  const h = harness();
  const Component = createModelEvaluationComponent(h.React, async (url, options) => {
    request = { url, options };
    return { ok: true, json: async () => fixture };
  });
  assert.match(textOf(h.render(Component)), /Loading evaluation metrics/);
  h.runEffect();
  await new Promise(setImmediate);
  const output = textOf(h.render(Component));
  assert.equal(request.url, METRICS_ENDPOINT);
  assert.equal(request.options.method, "GET");
  for (const text of ["E1 standard", "E1 heavy-noise", "E2 standard field metrics",
    "E2 heavy-noise field metrics", "LinearSVC", "0.4", "abc123", "Synthetic evaluation only",
    "E3 vs E3b", "E4 hard-negative false-merge rate", "E5 skipped-month recall",
    "E6 false-positive rate", "E7 forecast MAE / RMSE", "Not recorded", "cross_author_stress.macro_f1",
    "cross_author_stress.merchant_norm.f1"]) {
    assert.ok(output.includes(text), `missing rendered text: ${text}`);
  }
  assert.ok(output.includes("0.95"));
  assert.ok(output.includes("amount_paise"));
  const standardTable = findByKey(h.render(Component), "E2 standard field metrics");
  const cells = descendantsOfType(standardTable, "td").map((cell) => textOf(cell).trim());
  assert.equal(cells[2], "0", "zero absent_by_design must not be shown as missing");
  assert.equal(cells[8], "0", "zero false_positive must not be shown as missing");
});

test("component renders empty and request-error states", async () => {
  const emptyHarness = harness();
  const Empty = createModelEvaluationComponent(emptyHarness.React, async () => ({
    ok: true, json: async () => ({ experiments: { E1: null, E2: null } }),
  }));
  emptyHarness.render(Empty);
  emptyHarness.runEffect();
  await new Promise(setImmediate);
  assert.match(textOf(emptyHarness.render(Empty)), /No evaluation metrics are available/);

  const errorHarness = harness();
  const Failed = createModelEvaluationComponent(errorHarness.React, async () => { throw new Error("offline fixture"); });
  errorHarness.render(Failed);
  errorHarness.runEffect();
  await new Promise(setImmediate);
  assert.match(textOf(errorHarness.render(Failed)), /Unable to load metrics: offline fixture/);
});

test("metrics client rejects unsuccessful or malformed API responses", async () => {
  await assert.rejects(fetchCanonicalMetrics(async () => ({ ok: false, status: 503 })), /503/);
  await assert.rejects(fetchCanonicalMetrics(async () => ({ ok: true, json: async () => [] })), /invalid document/);
  await assert.rejects(fetchCanonicalMetrics(async () => ({
    ok: true, json: async () => ({ experiments: "not-an-object" }),
  })), /invalid experiments data/);
});

test("component preserves zero support and tolerates missing optional metrics", async () => {
  const h = harness();
  const metrics = { experiments: {
    E1_v2: { synthetic_test: { standard_test: { support: [0, 1], macro_f1: 0 } } },
    E2_v2: { synthetic_test: { standard: { amount_paise: { support: 0, correct: 0 } } } },
  } };
  const Component = createModelEvaluationComponent(h.React, async () => ({ ok: true, json: async () => metrics }));
  h.render(Component);
  h.runEffect();
  await new Promise(setImmediate);
  const output = h.render(Component);
  const text = textOf(output);
  assert.ok(text.includes("Macro-F1: 0"));
  assert.ok(text.includes("Not recorded"));
  const e2Section = findByKey(output, "E2 standard field metrics");
  const cells = descendantsOfType(e2Section, "td").map((cell) => textOf(cell).trim());
  assert.equal(cells[1], "0", "zero support must be displayed");
  assert.equal(cells[6], "0", "zero correct count must be displayed");
});
