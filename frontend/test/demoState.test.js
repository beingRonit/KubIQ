import test from "node:test";
import assert from "node:assert/strict";
import { createInitialDemoState, demoDataReducer, calculateKpis, calculateCategoryExpenses } from "../src/state/demoState.js";
import { pageRoutes, routeForPath } from "../src/app/routePaths.js";

test("provider state initializes all shared demo datasets", () => {
  const state = createInitialDemoState();
  assert.ok(state.transactions.length > 0);
  assert.ok(state.recurring.length > 0);
  assert.ok(state.anomalies.length > 0);
});

test("transaction update is shared and does not mutate prior state", () => {
  const initial = createInitialDemoState();
  const next = demoDataReducer(initial, { type: "transaction/update", id: "t2025-04-bigbasket", patch: { category: "Food" } });
  assert.equal(next.transactions.find((row) => row.id === "t2025-04-bigbasket").category, "Food");
  assert.equal(initial.transactions.find((row) => row.id === "t2025-04-bigbasket").category, "Groceries");
  assert.equal(next.recurring, initial.recurring);
});

test("sample import is idempotent and reset restores all datasets and edits", () => {
  let state = createInitialDemoState();
  const baseline = createInitialDemoState();
  state = demoDataReducer(state, { type: "transaction/update", id: "t2025-04-bigbasket", patch: { category: "Food" } });
  const importedOnce = demoDataReducer(state, { type: "sample/import" });
  const importedTwice = demoDataReducer(importedOnce, { type: "sample/import" });
  assert.deepEqual(importedTwice.transactions, baseline.transactions);
  assert.equal(new Set(importedTwice.transactions.map((row) => row.id)).size, importedTwice.transactions.length);
  const reset = demoDataReducer(importedTwice, { type: "demo/reset" });
  assert.deepEqual(reset, baseline);
  assert.notEqual(reset.recurring, importedTwice.recurring);
  assert.notEqual(reset.anomalies, importedTwice.anomalies);
});

test("KPI calculations use income minus expenses and anomaly state", () => {
  const state = createInitialDemoState();
  const kpis = calculateKpis(state.transactions, state.anomalies);
  assert.equal(kpis.income, 225000);
  assert.equal(kpis.expenses, 85492);
  assert.equal(kpis.netCashFlow, 139508);
  assert.equal(kpis.anomalyCount, 3);
});

test("each preview month earns 75,000 from two income sources", () => {
  const { transactions } = createInitialDemoState();
  for (const month of ["2025-04", "2025-05", "2025-06"]) {
    const income = transactions.filter(
      (row) => row.date.startsWith(month) && row.type === "Income" && row.amount > 0,
    );
    assert.equal(income.reduce((sum, row) => sum + row.amount, 0), 75000, `${month} income`);
    assert.equal(new Set(income.map((row) => row.merchant)).size, 2, `${month} income sources`);
  }
});

test("preview dataset covers everyday categories and current OTT services", () => {
  const { transactions } = createInitialDemoState();
  const categories = new Set(transactions.filter((row) => row.type === "Expense").map((row) => row.category));
  for (const category of ["Groceries", "Food", "Shopping", "Utilities", "Subscriptions", "Travel", "Health"]) {
    assert.ok(categories.has(category), `missing category ${category}`);
  }
  const merchants = new Set(transactions.map((row) => row.merchant));
  for (const merchant of ["Netflix", "JioHotstar", "Amazon Prime Video", "YouTube Premium", "Spotify India"]) {
    assert.ok(merchants.has(merchant), `missing merchant ${merchant}`);
  }
  assert.ok(!transactions.some((row) => /tata power/i.test(row.merchant)), "Tata Power must not be in the preview dataset");
});

test("category calculations exclude income and use expense total denominator", () => {
  const state = createInitialDemoState();
  const categories = calculateCategoryExpenses(state.transactions);
  assert.equal(categories.reduce((sum, row) => sum + row.total, 0), 85492);
  assert.equal(categories.find((row) => row.category === "Groceries").total, 6750);
  assert.ok(Math.abs(categories.reduce((sum, row) => sum + row.percent, 0) - 100) < 1e-9);
  assert.ok(!categories.some((row) => row.category === "Income"));
});

test("every implemented page has a direct URL and unknown routes resolve to Not Found", () => {
  assert.equal(pageRoutes.length, 13);
  assert.equal(routeForPath("/"), "Dashboard");
  assert.equal(routeForPath("/transactions"), "Transactions");
  assert.equal(routeForPath("/chat"), "Chat");
  assert.equal(routeForPath("/model-evaluation"), "Model Evaluation");
  assert.equal(routeForPath("/settings"), "Settings");
  assert.equal(routeForPath("/privacy-policy"), "Privacy Policy");
  assert.equal(routeForPath("/terms"), "Terms and Conditions");
  assert.equal(routeForPath("/not-a-page"), null);
});
