import assert from "node:assert/strict";
import test from "node:test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  KUBI_VIDEO_FILES,
  MASCOT_STATES,
  THINKING_MIN_MS,
  TYPING_MIN_MS,
  kubiVideoUrl,
  runChatSequence,
} from "../src/chat/kubiMascot.js";

const projectRoot = fileURLToPath(new URL("..", import.meta.url));
const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

test("every mascot state maps to its inspected MP4 with a stable public URL", () => {
  assert.deepEqual(Object.keys(KUBI_VIDEO_FILES), ["greet", "typing", "thinking", "speaking"]);
  assert.equal(kubiVideoUrl(MASCOT_STATES.GREET), "/kubi/greet.mp4");
  assert.equal(kubiVideoUrl(MASCOT_STATES.TYPING), "/kubi/typing.mp4");
  assert.equal(kubiVideoUrl(MASCOT_STATES.THINKING), "/kubi/thinking.mp4");
  assert.equal(kubiVideoUrl(MASCOT_STATES.SPEAKING), "/kubi/speaking.mp4");
  assert.equal(kubiVideoUrl(MASCOT_STATES.GREET, "/app/"), "/app/kubi/greet.mp4");
  assert.equal(kubiVideoUrl(MASCOT_STATES.GREET, "/app"), "/app/kubi/greet.mp4");
  assert.throws(() => kubiVideoUrl("dancing"), /Unknown Kubi mascot state/);
});

test("the original and public copies of all four videos exist", () => {
  for (const file of Object.values(KUBI_VIDEO_FILES)) {
    assert.ok(existsSync(join(projectRoot, "Kubi", file)), `missing original ${file}`);
    assert.ok(existsSync(join(projectRoot, "public", "kubi", file)), `missing public ${file}`);
  }
});

test("minimum typing and thinking windows are five seconds", () => {
  assert.equal(TYPING_MIN_MS, 5000);
  assert.equal(THINKING_MIN_MS, 5000);
});

test("the shared chat provider drives the mascot through the orchestrator", () => {
  const page = readFileSync(join(projectRoot, "src", "pages", "Chat.jsx"), "utf8");
  assert.match(page, /<KubiMascot state=\{mascotState\}/);

  // The request lifecycle moved out of the page so it survives navigation.
  const provider = readFileSync(join(projectRoot, "src", "state", "ChatSessionContext.jsx"), "utf8");
  assert.match(provider, /runChatSequence\(/);
  assert.match(provider, /TYPING_MIN_MS/);
  assert.match(provider, /THINKING_MIN_MS/);
  assert.ok(!provider.includes("setInterval"), "the provider must not schedule its own typewriter timer");
  assert.ok(!page.includes("setInterval"), "Chat.jsx must not schedule its own typewriter timer");
});

test("a fast reply still honours both minimums before speaking", async () => {
  const phases = [];
  const replies = [];
  const waits = [];

  const result = await runChatSequence({
    query: async () => "answer",
    onPhase: (phase) => phases.push(phase),
    onReply: (reply) => replies.push(reply),
    wait: async (ms) => { waits.push(ms); },
  });

  assert.equal(result.status, "speaking");
  assert.deepEqual(waits, [TYPING_MIN_MS, THINKING_MIN_MS]);
  assert.deepEqual(phases, ["typing", "thinking", "speaking"]);
  assert.deepEqual(replies, ["answer"]);
});

test("a slow reply keeps thinking active until the request settles", async () => {
  let resolveQuery;
  const pending = new Promise((resolve) => { resolveQuery = resolve; });
  const phases = [];
  const replies = [];

  const sequence = runChatSequence({
    query: () => pending,
    onPhase: (phase) => phases.push(phase),
    onReply: (reply) => replies.push(reply),
    wait: async () => {},
  });

  await flush();
  assert.deepEqual(phases, ["typing", "thinking"]);
  assert.equal(replies.length, 0, "speaking must wait for the backend response");

  resolveQuery("slow answer");
  await sequence;
  assert.deepEqual(phases, ["typing", "thinking", "speaking"]);
  assert.deepEqual(replies, ["slow answer"]);
});

test("a failed request returns to greet, reports the error and never speaks", async () => {
  const failure = new Error("Cannot reach the KubIQ API.");
  const phases = [];
  const errors = [];
  const replies = [];

  const result = await runChatSequence({
    query: async () => { throw failure; },
    onPhase: (phase) => phases.push(phase),
    onReply: (reply) => replies.push(reply),
    onError: (error) => errors.push(error),
    // Yield a tick so the rejected request is observed before the typing
    // window elapses, as it would be during the real 5-second minimum.
    wait: async () => { await flush(); },
  });

  assert.equal(result.status, "failed");
  assert.deepEqual(phases, ["typing", "greet"]);
  assert.deepEqual(errors, [failure]);
  assert.deepEqual(replies, []);
});

test("a cancelled sequence stops silently and never speaks", async () => {
  const phases = [];
  const errors = [];
  const replies = [];

  const result = await runChatSequence({
    query: () => new Promise(() => {}),
    onPhase: (phase) => phases.push(phase),
    onReply: (reply) => replies.push(reply),
    onError: (error) => errors.push(error),
    wait: async () => {},
    isCancelled: () => true,
  });

  assert.equal(result.status, "failed");
  assert.deepEqual(phases, ["typing"]);
  assert.deepEqual(errors, []);
  assert.deepEqual(replies, []);
});
