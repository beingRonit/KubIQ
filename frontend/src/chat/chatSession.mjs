/**
 * Pure chat-session state model.
 *
 * The transcript lives in memory only, above the route outlet, so it survives
 * page navigation and is destroyed with the provider when the authenticated
 * session ends. Every turn carries the provider sequence number that created
 * it, so a reply from an older session can never enter the current transcript.
 */
import { MASCOT_STATES } from "./kubiMascot.js";

export function createChatState(generation = 0) {
  return {
    messages: [],
    busy: false,
    mascotState: MASCOT_STATES.GREET,
    draft: "",
    sequence: 0,
    generation,
  };
}

export function isCurrentSequence(state, sequence) {
  return sequence === state.sequence;
}

export function chatReducer(state, action) {
  switch (action.type) {
    case "draft":
      return { ...state, draft: action.value };

    case "send": {
      // A new turn must be newer than the last accepted one.
      if (action.sequence <= state.sequence) return state;
      const entry = {
        id: action.id,
        question: action.question,
        reply: null,
        pending: true,
        error: "",
        revealing: false,
      };
      return {
        ...state,
        sequence: action.sequence,
        messages: [...state.messages, entry],
        busy: true,
        mascotState: MASCOT_STATES.TYPING,
        draft: "",
      };
    }

    case "retry": {
      if (action.sequence <= state.sequence) return state;
      return {
        ...state,
        sequence: action.sequence,
        busy: true,
        mascotState: MASCOT_STATES.TYPING,
        messages: state.messages.map((entry) =>
          entry.id === action.id
            ? { ...entry, reply: null, pending: true, error: "", revealing: false }
            : entry,
        ),
      };
    }

    case "phase":
      if (action.sequence !== state.sequence) return state;
      return { ...state, mascotState: action.mascotState };

    case "reply": {
      if (action.sequence !== state.sequence) return state;
      return {
        ...state,
        mascotState: MASCOT_STATES.SPEAKING,
        messages: state.messages.map((entry) =>
          entry.id === action.id
            ? { ...entry, reply: action.reply, pending: false, error: "", revealing: true }
            : entry,
        ),
      };
    }

    case "error": {
      if (action.sequence !== state.sequence) return state;
      return {
        ...state,
        busy: false,
        mascotState: MASCOT_STATES.GREET,
        messages: state.messages.map((entry) =>
          entry.id === action.id
            ? { ...entry, reply: null, pending: false, error: action.message, revealing: false }
            : entry,
        ),
      };
    }

    case "revealed": {
      return {
        ...state,
        busy: false,
        mascotState: MASCOT_STATES.GREET,
        messages: state.messages.map((entry) =>
          entry.id === action.id && entry.revealing
            ? { ...entry, revealing: false }
            : entry,
        ),
      };
    }

    // A session reset discards the transcript, ends any pending turn and
    // advances the sequence so late replies cannot be applied.
    case "reset":
      // Keep the sequence ahead of any request that is still in flight, so a
      // late reply from the previous session can never match the new state.
      return { ...createChatState(state.generation + 1), sequence: state.sequence + 1 };

    default:
      return state;
  }
}
