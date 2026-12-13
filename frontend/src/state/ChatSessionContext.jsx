import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
} from "react";
import { sileo } from "sileo";
import {
  MASCOT_STATES,
  THINKING_MIN_MS,
  TYPING_MIN_MS,
  runChatSequence,
} from "../chat/kubiMascot.js";
import { chatReducer, createChatState } from "../chat/chatSession.mjs";

const ChatSessionContext = createContext(null);

/**
 * Owns the Kubi conversation for one authenticated session.
 *
 * The provider sits above the route outlet, so navigating between pages keeps
 * the transcript, the busy state and any in-flight request alive. It holds no
 * token and writes nothing to browser storage: the state is in memory and is
 * discarded when the provider unmounts (sign-out, expiry, new login).
 *
 * Callers pass the data-bound request, so this provider never needs the API
 * client or the active profile:
 *   send(text, (signal) => client.queryChat(profile.id, text, range, { signal }))
 */
export function ChatSessionProvider({ children }) {
  const [state, dispatch] = useReducer(chatReducer, undefined, () => createChatState(0));
  const sequenceRef = useRef(0);
  const busyRef = useRef(false);
  const abortRef = useRef(null);
  const timersRef = useRef(new Set());

  const trackedWait = useCallback((ms) => new Promise((resolve) => {
    const id = setTimeout(() => {
      timersRef.current.delete(id);
      resolve();
    }, ms);
    timersRef.current.add(id);
  }), []);

  // Session end: invalidate the sequence, abort the request and drop timers.
  useEffect(() => () => {
    sequenceRef.current += 1;
    busyRef.current = false;
    abortRef.current?.abort();
    for (const id of timersRef.current) clearTimeout(id);
    timersRef.current.clear();
  }, []);

  const run = useCallback(async (text, query, retryId = null) => {
    const clean = String(text ?? "").trim();
    if (!clean || busyRef.current || typeof query !== "function") return;

    busyRef.current = true;
    const entryId = retryId ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`;
    const sequence = ++sequenceRef.current;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    dispatch(
      retryId
        ? { type: "retry", id: entryId, sequence }
        : { type: "send", id: entryId, question: clean, sequence },
    );

    const result = await runChatSequence({
      query: () => query(controller.signal),
      onPhase: (mascotState) => dispatch({ type: "phase", mascotState, sequence }),
      onReply: (reply) => {
        if (sequence !== sequenceRef.current) return;
        dispatch({ type: "reply", id: entryId, reply, sequence });
      },
      onError: (error) => {
        if (sequence !== sequenceRef.current) return;
        const message = error?.message || "Kubi couldn't process your question.";
        dispatch({ type: "error", id: entryId, message, sequence });
        sileo.error({ title: "Kubi couldn't answer", description: message });
        busyRef.current = false;
      },
      typingMs: TYPING_MIN_MS,
      thinkingMs: THINKING_MIN_MS,
      wait: trackedWait,
      isCancelled: () => sequence !== sequenceRef.current,
    });

    if (result.status === "failed" && sequence === sequenceRef.current) {
      busyRef.current = false;
    }
  }, [trackedWait]);

  const send = useCallback((text, query) => run(text, query), [run]);
  const retry = useCallback((entry, query) => run(entry?.question, query, entry?.id), [run]);

  const finishReveal = useCallback((id) => {
    dispatch({ type: "revealed", id });
    busyRef.current = false;
  }, []);

  const setDraft = useCallback((value) => dispatch({ type: "draft", value }), []);

  const value = useMemo(() => ({
    messages: state.messages,
    busy: state.busy,
    mascotState: state.mascotState,
    draft: state.draft,
    setDraft,
    send,
    retry,
    finishReveal,
    busyLabel: state.busy
      ? (state.mascotState === MASCOT_STATES.TYPING ? "Typing…"
        : state.mascotState === MASCOT_STATES.SPEAKING ? "Speaking…" : "Thinking…")
      : "Send",
  }), [state, setDraft, send, retry, finishReveal]);

  return <ChatSessionContext.Provider value={value}>{children}</ChatSessionContext.Provider>;
}

export function useChatSession() {
  const value = useContext(ChatSessionContext);
  if (!value) throw new Error("useChatSession must be used within ChatSessionProvider");
  return value;
}
