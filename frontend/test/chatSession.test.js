import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chatReducer, createChatState, isCurrentSequence } from "../src/chat/chatSession.mjs";
import { MASCOT_STATES } from "../src/chat/kubiMascot.js";

const projectRoot = fileURLToPath(new URL("..", import.meta.url));
const read = (path) => readFileSync(join(projectRoot, path), "utf8");
const reply = { answer: "Your expenses are …", intent: "EXPENSES", limitations: [], evidenceTransactionIds: [] };

function sendMessage(state, { id = "1-abc", question = "Hi", sequence = state.sequence } = {}) {
  return chatReducer(state, { type: "send", id, question, sequence });
}

test("a sent message is appended once, in order, with a pending reply", () => {
  let state = createChatState();
  state = sendMessage(state, { sequence: 1 });
  state = sendMessage(state, { id: "2-def", question: "What did I spend?", sequence: 2 });

  assert.deepEqual(state.messages.map((entry) => entry.question), ["Hi", "What did I spend?"]);
  assert.equal(state.messages[0].pending, true);
  assert.equal(state.busy, true);
  assert.equal(state.mascotState, MASCOT_STATES.TYPING);
  assert.equal(state.draft, "");
});

test("a reply resolves only its own entry and keeps the other untouched", () => {
  let state = createChatState();
  state = sendMessage(state, { id: "a", sequence: 1 });
  state = sendMessage(state, { id: "b", question: "Second", sequence: 2 });

  state = chatReducer(state, { type: "reply", id: "a", reply, sequence: 2 });
  assert.equal(state.messages[0].reply, reply);
  assert.equal(state.messages[0].pending, false);
  assert.equal(state.messages[0].revealing, true);
  assert.equal(state.messages[1].pending, true);
  assert.equal(state.mascotState, MASCOT_STATES.SPEAKING);
});

test("finishing the reveal clears busy and returns the mascot to greet", () => {
  let state = createChatState();
  state = sendMessage(state, { id: "a", sequence: 1 });
  state = chatReducer(state, { type: "reply", id: "a", reply, sequence: 1 });
  state = chatReducer(state, { type: "revealed", id: "a" });

  assert.equal(state.messages[0].revealing, false);
  assert.equal(state.busy, false);
  assert.equal(state.mascotState, MASCOT_STATES.GREET);
});

test("an error ends the turn without losing the question", () => {
  let state = createChatState();
  state = sendMessage(state, { id: "a", sequence: 1 });
  state = chatReducer(state, { type: "error", id: "a", message: "No network", sequence: 1 });

  assert.equal(state.messages[0].error, "No network");
  assert.equal(state.messages[0].pending, false);
  assert.equal(state.messages[0].question, "Hi");
  assert.equal(state.busy, false);
});

test("a reset clears the transcript and advances the session", () => {
  let state = createChatState(3);
  state = sendMessage(state, { sequence: 1 });
  state = chatReducer(state, { type: "reset" });

  assert.deepEqual(state.messages, []);
  assert.equal(state.busy, false);
  assert.equal(state.generation, 4);
  assert.equal(state.mascotState, MASCOT_STATES.GREET);
});

test("a late reply from an older sequence is ignored", () => {
  let state = createChatState();
  state = sendMessage(state, { id: "old", sequence: 1 });
  const afterReset = chatReducer(state, { type: "reset" });

  assert.equal(isCurrentSequence(afterReset, 1), false);

  const afterLateReply = chatReducer(afterReset, { type: "reply", id: "old", reply, sequence: 1 });
  assert.deepEqual(afterLateReply.messages, []);
  assert.equal(afterLateReply.busy, false);

  const afterLateSend = chatReducer(afterReset, { type: "send", id: "late", question: "Hi", sequence: 0 });
  assert.deepEqual(afterLateSend.messages, []);
});

test("a retry reopens the same entry instead of adding a duplicate", () => {
  let state = createChatState();
  state = sendMessage(state, { id: "a", sequence: 1 });
  state = chatReducer(state, { type: "error", id: "a", message: "Failed", sequence: 1 });
  state = chatReducer(state, { type: "retry", id: "a", sequence: 2 });

  assert.equal(state.messages.length, 1);
  assert.equal(state.messages[0].pending, true);
  assert.equal(state.messages[0].error, "");
});

test("a reply that resolves while the Chat page is unmounted lands once and keeps busy until the reveal", () => {
  let state = createChatState();
  state = sendMessage(state, { id: "away", question: "What did I spend?", sequence: 1 });

  // Leaving the route does not touch the transcript or the pending turn: the
  // provider sits above the outlet.
  const whileAway = state;
  assert.equal(whileAway.messages.length, 1);
  assert.equal(whileAway.messages[0].pending, true);
  assert.equal(whileAway.busy, true);

  // The request resolves while the page is unmounted.
  state = chatReducer(whileAway, { type: "reply", id: "away", reply, sequence: 1 });
  assert.equal(state.messages.length, 1);
  assert.equal(state.messages[0].pending, false);
  assert.equal(state.messages[0].reply, reply);
  assert.equal(state.busy, true, "busy lasts until the answer reveal finishes");

  // Returning to the page replays the reveal, which ends the turn exactly once.
  state = chatReducer(state, { type: "revealed", id: "away" });
  const afterSecondReveal = chatReducer(state, { type: "revealed", id: "away" });
  assert.equal(afterSecondReveal.busy, false);
  assert.equal(afterSecondReveal.messages.length, 1);
  assert.equal(afterSecondReveal.messages.filter((entry) => entry.reply === reply).length, 1);
});

test("only the provider end-of-session cleanup aborts a request and advances the sequence", () => {
  const provider = read("src/state/ChatSessionContext.jsx");
  assert.match(provider, /sequenceRef\.current \+= 1/);
  assert.match(provider, /abortRef\.current\?\.abort\(\)/);

  const page = read("src/pages/Chat.jsx");
  assert.ok(!/abortRef|\.abort\(/.test(page), "the page never aborts the shared request");
});

test("the provider sits above the route outlet and is keyed by session generation", () => {
  const gate = read("src/auth/AuthGate.jsx");
  assert.match(gate, /<ChatSessionProvider key=\{auth\.generation\}>/);
  assert.match(gate, /<FinanceDataProvider key=\{auth\.profile\.id\}>/);
  assert.ok(
    gate.indexOf("<ChatSessionProvider") < gate.indexOf("<FinanceDataProvider"),
    "chat provider must wrap the profile-keyed data provider",
  );

  const auth = read("src/auth/AuthContext.jsx");
  assert.match(auth, /generationRef\.current \+= 1/);
  assert.ok(!/generation:\s*session\.token/.test(auth), "the token must not be used as chat identity");
});

test("chat pages do not persist transcripts or abort on route unmount", () => {
  const provider = read("src/state/ChatSessionContext.jsx");
  assert.ok(!/localStorage|sessionStorage|indexedDB/.test(provider), "chat state must stay in memory");
  assert.ok(!/auth\.token|tokenRef/.test(provider), "the provider must not touch the auth token");

  const page = read("src/pages/Chat.jsx");
  assert.ok(!/localStorage|sessionStorage|indexedDB/.test(page), "the chat page must not persist messages");
  assert.ok(!/useEffect\(\(\) => \(\) => \{[\s\S]*abort/.test(page), "the page must not abort on navigation");
  assert.ok(!page.includes("useState(["), "messages must not live in page state");
});
