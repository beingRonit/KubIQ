import test from "node:test";
import assert from "node:assert/strict";
import {
  computeMenuPosition,
  estimateMenuHeight,
  findOptionIndex,
  findTypeaheadIndex,
  normalizeOptions,
  resolveSelectLabel,
} from "../src/lib/select-utils.js";

test("normalizes object, primitive, and disabled options", () => {
  assert.deepEqual(
    normalizeOptions([
      "A",
      2,
      { value: "x", label: "Extended", disabled: true },
      { value: "y" },
      null,
    ]),
    [
      { value: "A", label: "A", disabled: false },
      { value: 2, label: "2", disabled: false },
      { value: "x", label: "Extended", disabled: true },
      { value: "y", label: "y", disabled: false },
      { value: null, label: "", disabled: false },
    ]
  );
  assert.deepEqual(normalizeOptions(undefined), []);
});

test("finds values without coercing numbers and strings", () => {
  const options = normalizeOptions([
    { value: 3, label: "3 months" },
    { value: "3", label: "Three" },
  ]);
  assert.equal(findOptionIndex(options, 3), 0);
  assert.equal(findOptionIndex(options, "3"), 1);
  assert.equal(findOptionIndex(options, 6), -1);
});

test("resolves the selected label, then placeholder, then raw value", () => {
  const options = normalizeOptions([
    { value: "", label: "All types" },
    { value: "LARGE", label: "Large" },
  ]);
  assert.equal(resolveSelectLabel(options, "LARGE", "Select"), "Large");
  assert.equal(resolveSelectLabel(options, "", "Select"), "All types");
  assert.equal(resolveSelectLabel(options, "UNKNOWN", "Select"), "Select");
  assert.equal(resolveSelectLabel(options, "UNKNOWN"), "UNKNOWN");
  assert.equal(resolveSelectLabel(options, undefined, "Select"), "Select");
});

test("positions a menu below a trigger that has room", () => {
  const position = computeMenuPosition(
    { top: 100, bottom: 130, left: 40 },
    {
      viewportWidth: 1000,
      viewportHeight: 800,
      menuWidth: 160,
      menuHeight: 300,
    }
  );
  assert.deepEqual(position, {
    placement: "bottom",
    top: 136,
    left: 40,
    width: 160,
    maxHeight: 300,
  });
});

test("flips the menu above when the space below is too small", () => {
  const position = computeMenuPosition(
    { top: 700, bottom: 740, left: 900 },
    {
      viewportWidth: 1000,
      viewportHeight: 800,
      menuWidth: 200,
      menuHeight: 200,
    }
  );
  assert.deepEqual(position, {
    placement: "top",
    top: 494,
    left: 792,
    width: 200,
    maxHeight: 200,
  });
});

test("clamps the menu inside the viewport on both axes", () => {
  const offLeft = computeMenuPosition(
    { top: 100, bottom: 130, left: -20 },
    {
      viewportWidth: 1000,
      viewportHeight: 800,
      menuWidth: 160,
      menuHeight: 120,
    }
  );
  assert.equal(offLeft.left, 8);

  const offRight = computeMenuPosition(
    { top: 100, bottom: 130, left: 960 },
    {
      viewportWidth: 1000,
      viewportHeight: 800,
      menuWidth: 300,
      menuHeight: 120,
    }
  );
  assert.equal(offRight.left, 692);
  assert.equal(offRight.width, 300);

  const tiny = computeMenuPosition(
    { top: 10, bottom: 20, left: 10 },
    {
      viewportWidth: 120,
      viewportHeight: 80,
      menuWidth: 300,
      menuHeight: 300,
    }
  );
  assert.equal(tiny.width, 104);
  assert.equal(tiny.maxHeight, 46);
});

test("estimates menu height, capped at the CSS max height", () => {
  assert.equal(estimateMenuHeight(0), 8);
  assert.equal(estimateMenuHeight(3), 122);
  assert.equal(estimateMenuHeight(10), 256);
});

test("findTypeaheadIndex matches case-insensitively, skips disabled, and cycles", () => {
  const options = normalizeOptions([
    { value: "food", label: "Food" },
    { value: "fuel", label: "Fuel", disabled: true },
    { value: "fees", label: "Fees" },
    { value: "salary", label: "Salary" },
    { value: "subs", label: "Subscriptions" },
  ]);

  assert.equal(findTypeaheadIndex(options, "s", -1), 3);
  assert.equal(findTypeaheadIndex(options, "s", 3), 4);
  assert.equal(findTypeaheadIndex(options, "s", 4), 3);
  assert.equal(findTypeaheadIndex(options, "f", 0), 2);
  assert.equal(findTypeaheadIndex(options, "fu", 0), -1);
  assert.equal(findTypeaheadIndex(options, "sa", 0), 3);
  assert.equal(findTypeaheadIndex(options, " ", 0), -1);
});
