import { useEffect, useMemo, useRef, useState } from "react";
import { normaliseAnswer } from "../../../ChatAnswer.mjs";

/**
 * Progressive typewriter reveal for Kubi's answer.
 *
 * The full answer is always present in the DOM for assistive technology (the
 * `sr-only` node); only the visual copy is revealed progressively. This keeps
 * the answer readable even if the animation is interrupted and avoids the
 * StrictMode one-time-ref bug that previously blanked the visible text.
 */
export default function KubiAnswerReveal({
  text,
  onComplete,
  reducedMotion = false,
  tickMs = 16,
}) {
  const full = useMemo(() => normaliseAnswer(text), [text]);
  const [revealed, setRevealed] = useState(reducedMotion ? full.length : 0);
  const onCompleteRef = useRef(onComplete);
  onCompleteRef.current = onComplete;

  useEffect(() => {
    if (reducedMotion) {
      setRevealed(full.length);
      const id = setTimeout(() => onCompleteRef.current?.(), 0);
      return () => clearTimeout(id);
    }

    setRevealed(0);
    let index = 0;
    // Aim for roughly a 5–7 second reveal regardless of answer length so the
    // Speaking clip and the text finish together on typical answers.
    const chunk = Math.max(1, Math.ceil(full.length / 400));
    const id = setInterval(() => {
      index = Math.min(full.length, index + chunk);
      setRevealed(index);
      if (index >= full.length) {
        clearInterval(id);
        onCompleteRef.current?.();
      }
    }, tickMs);

    return () => clearInterval(id);
  }, [full, reducedMotion, tickMs]);

  const visible = full.slice(0, revealed);

  return (
    <>
      <p
        className="mt-2 whitespace-pre-line break-words text-sm leading-6 text-ink"
        data-testid="kubi-answer-typing"
        aria-hidden="true"
      >
        {visible}
        <span
          className="ml-0.5 inline-block h-4 w-[2px] animate-pulse bg-current align-middle"
          aria-hidden="true"
        />
      </p>
      <span className="sr-only" data-testid="kubi-answer">
        {full}
      </span>
    </>
  );
}
