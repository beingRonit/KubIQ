/**
 * Kubi's visible assistant answer.
 *
 * The answer is rendered in full on the very first render: it owns no state, no
 * effects and no timers. An effect-driven typewriter previously stored a
 * one-time flag in a ref, so React Strict Mode's setup → cleanup → setup replay
 * cleared the interval and then returned early, leaving the visible paragraph
 * empty while an `sr-only` copy held the text (Kubi appeared silent).
 */

export const ANSWER_FALLBACK =
  "Kubi couldn't produce a readable answer for that question. Please try again.";

export function normaliseAnswer(text) {
  if (typeof text !== "string") return ANSWER_FALLBACK;
  const trimmed = text.replace(/\r\n/g, "\n").trim();
  return trimmed || ANSWER_FALLBACK;
}

export function createChatAnswerComponent(React) {
  if (!React || typeof React.createElement !== "function") {
    throw new TypeError("A React runtime with createElement is required");
  }
  const h = React.createElement;

  return function ChatAnswer({ text }) {
    return h(
      "p",
      {
        className: "mt-2 whitespace-pre-line break-words text-sm leading-6 text-ink",
        "data-testid": "kubi-answer",
      },
      normaliseAnswer(text),
    );
  };
}
