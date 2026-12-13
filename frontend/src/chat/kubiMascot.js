/**
 * Kubi mascot state model, video mapping and request/animation orchestrator.
 *
 * The mascot has exactly four states. The files here mirror the original MP4s
 * in `frontend/Kubi/` (copied to `public/kubi/` for stable URLs):
 *   greet.mp4    1080x1080, 5s,  H.264
 *   typing.mp4   1080x1080, 5s,  H.264
 *   thinking.mp4 1080x1080, 10s, H.264
 *   speaking.mp4 1080x1080, 10s, H.264
 */

export const MASCOT_STATES = Object.freeze({
  GREET: "greet",
  TYPING: "typing",
  THINKING: "thinking",
  SPEAKING: "speaking",
});

export const KUBI_VIDEO_FILES = Object.freeze({
  greet: "greet.mp4",
  typing: "typing.mp4",
  thinking: "thinking.mp4",
  speaking: "speaking.mp4",
});

export const TYPING_MIN_MS = 5000;
export const THINKING_MIN_MS = 5000;

/**
 * Build a stable public asset URL for a mascot state.
 * `baseUrl` is Vite's `import.meta.env.BASE_URL` ("/" by default).
 */
export function kubiVideoUrl(state, baseUrl = "/") {
  const file = KUBI_VIDEO_FILES[state];
  if (!file) throw new Error(`Unknown Kubi mascot state: ${state}`);
  const base = String(baseUrl || "/");
  const withSlash = base.endsWith("/") ? base : `${base}/`;
  return `${withSlash}kubi/${file}`;
}

const defaultWait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Run one chat turn and drive the mascot phases.
 *
 * The backend request starts immediately and runs concurrently with the
 * minimum Typing and Thinking windows. Speaking only begins once both minimums
 * have elapsed AND the request has resolved successfully.
 *
 * `query` must resolve with the mapped reply (it should throw on failure).
 * The function returns after Speaking begins; the caller ends the sequence when
 * the answer reveal completes.
 */
export async function runChatSequence({
  query,
  onPhase = () => {},
  onReply = () => {},
  onError = () => {},
  typingMs = TYPING_MIN_MS,
  thinkingMs = THINKING_MIN_MS,
  wait = defaultWait,
  isCancelled = () => false,
}) {
  let settled = null;
  let failed = false;
  let errorHandled = false;

  const handleFailure = (error) => {
    if (errorHandled) return;
    errorHandled = true;
    failed = true;
    if (isCancelled()) return;
    onPhase(MASCOT_STATES.GREET);
    onError(error);
  };

  const request = Promise.resolve()
    .then(query)
    .then((reply) => {
      settled = { ok: true, reply };
    })
    .catch((error) => {
      settled = { ok: false, error };
    });

  // Fail fast: a rejected request stops the sequence without waiting out the
  // minimum animation windows.
  request.then(() => {
    if (settled && !settled.ok) handleFailure(settled.error);
  });

  onPhase(MASCOT_STATES.TYPING);
  await wait(typingMs);
  if (failed || isCancelled()) return { status: "failed" };

  onPhase(MASCOT_STATES.THINKING);
  await wait(thinkingMs);
  if (failed || isCancelled()) return { status: "failed" };

  // Ensure the request has actually settled before speaking.
  await request;
  if (failed || isCancelled()) return { status: "failed" };
  if (!settled || !settled.ok) {
    handleFailure(settled?.error);
    return { status: "failed" };
  }

  onPhase(MASCOT_STATES.SPEAKING);
  onReply(settled.reply);
  return { status: "speaking", reply: settled.reply };
}
