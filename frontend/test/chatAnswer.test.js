import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ANSWER_FALLBACK, createChatAnswerComponent, normaliseAnswer } from "../ChatAnswer.mjs";

const ChatAnswer = createChatAnswerComponent(React);

test("renders the complete visible answer on first paint without effects or timers", () => {
  const originalSetInterval = globalThis.setInterval;
  let intervals = 0;
  globalThis.setInterval = () => {
    intervals += 1;
    return 0;
  };
  try {
    const answer = "Your income in 2025-03 was \u20b975,000.00.";
    const html = renderToStaticMarkup(
      React.createElement(React.StrictMode, null, React.createElement(ChatAnswer, { text: answer })),
    );

    // The text is in the visible answer node, not only in an assistive copy.
    const nodeIndex = html.indexOf('data-testid="kubi-answer"');
    const textIndex = html.indexOf("75,000.00");
    assert.ok(nodeIndex >= 0, "answer paragraph is missing");
    assert.ok(textIndex > nodeIndex, "answer text is not inside the visible paragraph");
    assert.ok(!html.includes("sr-only"), "answer must not depend on an assistive-only copy");
    assert.ok(!html.includes("aria-hidden"), "answer must never be hidden from sighted users");
    assert.equal(intervals, 0, "answer rendering must not schedule a typewriter timer");
  } finally {
    globalThis.setInterval = originalSetInterval;
  }
});

test("a remount cannot blank the answer", () => {
  const answer = "Highest expense category in 2025-03 was Food at \u20b9250.00.";
  const first = renderToStaticMarkup(React.createElement(ChatAnswer, { text: answer }));
  const second = renderToStaticMarkup(React.createElement(ChatAnswer, { text: answer }));
  // No one-time guard exists, so every mount renders the full text again.
  assert.ok(first.includes("Food at \u20b9250.00"));
  assert.ok(second.includes("Food at \u20b9250.00"));
  assert.equal(first, second);
});

test("blank or missing answers become a visible fallback instead of an empty card", () => {
  assert.equal(normaliseAnswer("   "), ANSWER_FALLBACK);
  assert.equal(normaliseAnswer(null), ANSWER_FALLBACK);
  assert.equal(normaliseAnswer(undefined), ANSWER_FALLBACK);
  assert.equal(normaliseAnswer("  hello  "), "hello");

  // The markup escapes the apostrophe, so compare the leading wording.
  const html = renderToStaticMarkup(React.createElement(ChatAnswer, { text: "  " }));
  assert.ok(html.includes("Kubi couldn"));
  assert.ok(ANSWER_FALLBACK.startsWith("Kubi couldn"));
});

test("the real Chat answer component is the one used by the page source", () => {
  const pageSource = readFileSync(
    fileURLToPath(new URL("../src/pages/Chat.jsx", import.meta.url)),
    "utf8",
  );
  assert.match(pageSource, /createChatAnswerComponent/);
  assert.match(pageSource, /<ChatAnswer text=\{reply\.answer\} \/>/);
  // The old effect-driven typewriter (one-time ref + interval) must be gone.
  assert.ok(!pageSource.includes("startedRef"));
  assert.ok(!pageSource.includes("setInterval"));
  assert.ok(!pageSource.includes("sr-only\">{text}"));
});
