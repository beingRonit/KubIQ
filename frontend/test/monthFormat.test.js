import test from "node:test";
import assert from "node:assert/strict";
import { parseMonthKey, formatMonthKey } from "../src/lib/month-format.js";

test("month keys parse into an exact year and month", () => {
  assert.deepEqual(parseMonthKey("2026-06"), { year: 2026, month: 6 });
  assert.deepEqual(parseMonthKey("2025-12"), { year: 2025, month: 12 });
  assert.equal(parseMonthKey("2026-13"), null);
  assert.equal(parseMonthKey("2026-00"), null);
  assert.equal(parseMonthKey("2026-6"), null);
  assert.equal(parseMonthKey(""), null);
});

test("formatted labels derive the year from the selected key", () => {
  assert.equal(formatMonthKey("2026-06"), "June 2026");
  assert.equal(formatMonthKey("2025-06"), "June 2025");
  assert.equal(formatMonthKey("2026-01"), "January 2026");
});

test("formatted labels never concatenate a range and update with the year", () => {
  const label = formatMonthKey("2026-06");
  assert.equal(label.includes("to"), false);
  assert.match(label, /\b2026\b/);
  assert.doesNotMatch(label, /\b2025\b/);
  assert.notEqual(formatMonthKey("2026-06"), formatMonthKey("2025-06"));
});

test("formatted label falls back safely for unknown values", () => {
  assert.equal(formatMonthKey(undefined, "Select month"), "Select month");
  assert.equal(formatMonthKey("", "Select month"), "Select month");
  assert.equal(formatMonthKey("2026-13"), "2026-13");
});
