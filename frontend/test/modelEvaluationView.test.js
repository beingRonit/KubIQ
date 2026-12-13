import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  buildEvaluationViewModel,
  displayMetric,
  formatCount,
  formatPercent,
  formatThreshold,
  METHODOLOGY,
  METRIC_GLOSSARY,
  MODULE_STATUS,
} from "../ModelEvaluationView.mjs";

const metricsPath = fileURLToPath(new URL("../../results/metrics.json", import.meta.url));
const canonical = JSON.parse(readFileSync(metricsPath, "utf8"));
const e1Saved = canonical.experiments.E1_v2.synthetic_test;
const e2Saved = canonical.experiments.E2_v2.synthetic_test;

function moduleById(view, id) {
  return view.modules.find((module) => module.id === id);
}

function comparisonRow(e1, label) {
  return e1.comparison.rows.find((row) => row.label === label);
}

function tableRow(e2, field) {
  return e2.table.rows.find((row) => row[0] === field);
}

test("canonical artifact drives eight modules and split status counts", () => {
  const view = buildEvaluationViewModel(canonical);

  assert.deepEqual(view.modules.map((module) => module.id), ["E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8"]);
  assert.deepEqual(view.kpis, { total: 8, evaluated: 1, partial: 1, pending: 6 });
  assert.equal(view.hasMetrics, true);

  assert.equal(moduleById(view, "E1").status, MODULE_STATUS.EVALUATED);
  assert.equal(moduleById(view, "E2").status, MODULE_STATUS.PARTIAL);
});

test("E1 comparison keeps every saved value and the hold-out sizes", () => {
  const e1 = moduleById(buildEvaluationViewModel(canonical), "E1");

  assert.deepEqual(comparisonRow(e1, "Macro-F1"), { label: "Macro-F1", standard: "99.91%", heavy: "99.41%" });
  assert.equal(comparisonRow(e1, "Transaction precision").standard, "99.97%");
  assert.equal(comparisonRow(e1, "Transaction precision").heavy, "99.79%");
  assert.equal(comparisonRow(e1, "Transaction recall").standard, "100.00%");
  assert.equal(comparisonRow(e1, "Transaction recall").heavy, "100.00%");
  assert.equal(comparisonRow(e1, "Transaction F1").standard, "99.98%");
  assert.equal(comparisonRow(e1, "Transaction F1").heavy, "99.90%");
  assert.equal(e1.comparison.supports.label, "Hold-out emails");
  assert.equal(e1.comparison.supports.standard, "13,612");
  assert.equal(e1.comparison.supports.heavy, "2,106");
  assert.equal(e1.comparison.supports.standard, String(e1Saved.test_n).replace(/\B(?=(\d{3})+(?!\d))/g, ","));
  assert.ok(e1.notes.some((note) => /subgroup/.test(note)));
});

test("E2 table shows saved support, precision, recall and F1 for both subsets", () => {
  const e2 = moduleById(buildEvaluationViewModel(canonical), "E2");

  assert.deepEqual(e2.table.groups.map((group) => [group.label, group.span]), [
    ["Standard validation", 4],
    ["Heavy-noise subgroup", 4],
  ]);
  assert.deepEqual(e2.table.columns, ["Support", "Precision", "Recall", "F1", "Support", "Precision", "Recall", "F1"]);
  assert.equal(e2.table.rows.length, 5);

  const amount = tableRow(e2, "Amount");
  assert.deepEqual(amount, ["Amount", "12,412", "100.00%", "98.32%", "99.15%", "1,917", "100.00%", "92.80%", "96.27%"]);
  assert.equal(amount[1], formatCount(e2Saved.standard.amount_paise.support));
  assert.equal(amount[7], formatPercent(e2Saved.heavy_noise.amount_paise.recall));

  const merchant = tableRow(e2, "Merchant");
  assert.equal(merchant[4], "71.53%");
  assert.equal(merchant[8], "72.06%");

  const reference = tableRow(e2, "Reference ID");
  assert.equal(reference[1], "11,310");
  assert.equal(reference[5], "1,756");
  assert.equal(reference[6], "24.19%");
  assert.equal(reference[7], "4.67%");
  assert.equal(reference[8], "7.83%");

  assert.match(e2.supportNote, /Support counts only emails where the field can exist/);
  assert.match(e2.supportNote, /Reference ID: 1,102 standard/);
  assert.match(e2.supportNote, /Reference ID: 161 heavy-noise/);
  assert.match(e2.supportNote, /not counted as misses/);
});

test("E2 notes state the missing end-to-end score, weak fields and the snippet limit", () => {
  const e2 = moduleById(buildEvaluationViewModel(canonical), "E2");

  assert.ok(e2.notes.some((note) => /no single end-to-end extraction score/.test(note)));
  assert.ok(e2.notes.some((note) => /Merchant and Reference ID/.test(note)));
  assert.ok(e2.notes.some((note) => /predates the snippet change/.test(note)));
});

test("E3-E8 show Not Evaluated with no metrics and no comparison", () => {
  const view = buildEvaluationViewModel(canonical);

  assert.equal(MODULE_STATUS.PENDING, "Not Evaluated");
  assert.equal(view.kpis.pending, 6);

  for (const id of ["E3", "E4", "E5", "E6", "E7", "E8"]) {
    const module = moduleById(view, id);
    assert.equal(module.status, MODULE_STATUS.PENDING, id);
    assert.equal(module.status, "Not Evaluated", id);
    assert.equal(module.comparison, null, id);
    assert.equal(module.table, null, id);
    assert.equal(module.notes.length, 1, id);
  }
  assert.equal(moduleById(view, "E7").name, "Bill Increase Detection");
  assert.equal(moduleById(view, "E8").name, "Expense Forecasting");
});

test("provenance is grouped by experiment and keeps the exact threshold and hash", () => {
  const view = buildEvaluationViewModel(canonical);
  const groups = Object.fromEntries(view.provenanceGroups.map((group) => [group.title, group]));
  const rowsOf = (title) => Object.fromEntries(groups[title].rows.map((row) => [row.label, row]));

  assert.deepEqual(Object.keys(groups), ["Dataset", "E1 — email classification", "E2 — transaction extraction"]);

  const dataset = rowsOf("Dataset");
  assert.equal(dataset["Dataset version"].value, "0.10.0");
  assert.equal(dataset["Generator seed"].value, "42");
  assert.equal(dataset["Evaluation source"].value, "synthetic");

  const e1 = rowsOf("E1 — email classification");
  assert.equal(e1.Model.value, "LinearSVC");
  assert.equal(e1["Decision threshold"].value, "0.40");
  assert.equal(e1["Decision threshold"].detail, "Stored value 0.4000000000000001");
  assert.equal(e1["Split SHA-256"].value, e1Saved.split_sha256);
  assert.equal(e1["Standard hold-out emails"].value, "13,612");
  assert.equal(e1["Heavy-noise subgroup emails"].value, "2,106");

  const e2 = rowsOf("E2 — transaction extraction");
  assert.equal(e2["Split SHA-256"].value, e2Saved.split_sha256);
  assert.equal(e2["Standard test emails"].value, "12,412");
  assert.equal(e2["Heavy-noise subgroup emails"].value, "1,917");
  assert.equal(e2.Model, undefined);
  assert.equal(e2["Decision threshold"], undefined);
});

test("methodology and glossary use documented facts only and stay free of scores", () => {
  const view = buildEvaluationViewModel(canonical);
  const text = view.methodology.map((entry) => `${entry.label} ${entry.text}`).join(" ");

  assert.match(text, /0\.10\.0/);
  assert.match(text, /seed 42/);
  assert.match(text, /28 train, 6 validation and 6 test families/);
  assert.match(text, /63,175 train, 13,596 validation and 13,612 test/);
  assert.match(text, /frozen/);
  assert.match(text, /subgroup of the same held-out test pass, not a separate test set/);
  assert.doesNotMatch(text, /%/);
  assert.doesNotMatch(text, /2,127|2,109/);

  assert.deepEqual(view.glossary, METRIC_GLOSSARY);
  assert.deepEqual(view.methodology, METHODOLOGY);
  assert.deepEqual(view.glossary.map((entry) => entry.term), ["Macro-F1", "Precision", "Recall", "F1", "MAE", "RMSE", "MASE"]);
});

test("limitations keep the four documented limits and add the synthetic-data scope", () => {
  const view = buildEvaluationViewModel(canonical);
  const joined = view.limitations.join(" ");

  assert.match(joined, /synthetic evaluation data/);
  assert.match(joined, /No real-data evaluation result is approved/);
  assert.match(joined, /Only five of the 40 sender families contain negative examples/);
  assert.match(joined, /single-class macro-F1 is excluded/);
  assert.match(joined, /merchant and reference-ID extraction remain weak/);
  assert.match(joined, /predate the snippet change/);
});

test("helpers never invent a value", () => {
  assert.equal(displayMetric(null), "Not recorded");
  assert.equal(displayMetric(undefined), "Not recorded");
  assert.equal(displayMetric(""), "Not recorded");
  assert.equal(displayMetric(0), "0");
  assert.equal(formatPercent(null), "Not recorded");
  assert.equal(formatPercent(0), "0.00%");
  assert.equal(formatPercent(0.9990847212461131), "99.91%");
  assert.equal(formatCount(null), "Not recorded");
  assert.equal(formatCount(13612), "13,612");
  assert.deepEqual(formatThreshold(0.4000000000000001), { display: "0.40", exact: "0.4000000000000001" });
  assert.deepEqual(formatThreshold(0.5), { display: "0.50", exact: null });
  assert.deepEqual(formatThreshold(null), { display: "Not recorded", exact: null });
});

test("an empty or malformed artifact never invents a score", () => {
  for (const metrics of [null, {}, { experiments: null }, { experiments: { E1_v2: "not-an-object" } }]) {
    const view = buildEvaluationViewModel(metrics);
    assert.deepEqual(view.kpis, { total: 8, evaluated: 0, partial: 0, pending: 8 });
    assert.equal(view.hasMetrics, false);
    assert.ok(view.modules.every((module) => module.status === MODULE_STATUS.PENDING));
    assert.ok(view.modules.every((module) => module.comparison === null && module.table === null));
  }

  // The legacy single-class E1 partition (no negative examples) is still excluded.
  const legacy = buildEvaluationViewModel({
    experiments: { E1: { synthetic_test: { metrics: { macro_f1: 0.5, support: [0, 6574] } } } },
  });
  assert.equal(moduleById(legacy, "E1").status, MODULE_STATUS.PENDING);
  assert.ok(legacy.limitations.some((note) => /single-class macro-F1 is excluded/.test(note)));
});
