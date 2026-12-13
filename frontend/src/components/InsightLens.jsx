import React, { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import { useTheme } from "../state/ThemeContext.jsx";
import darkLogo from "../../kubiq-dark_transparent.png";
import lightLogo from "../../kubiq-light_transparent.png";

const REDUCED =
  typeof window !== "undefined" &&
  window.matchMedia &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// Entrance choreography. These values drive both the Motion transitions below
// and the completion timing, so the fallback can never drift from the real
// animation. The tagline is the last finite stage to animate.
const ENTRANCE_SECONDS = 0.4;
const LOGO_DELAY = REDUCED ? 0.2 : 0.8;
const TITLE_DELAY = REDUCED ? 0.25 : 0.85;
const TAGLINE_DELAY = REDUCED ? 0.3 : 0.9;
const INTRO_FALLBACK_MS = Math.round((TAGLINE_DELAY + ENTRANCE_SECONDS) * 1000) + 150;

// Once the whole intro has genuinely finished, hold the final composition for a
// full 3 seconds before the exit transition.
const HOLD_MS = 3000;
const EXIT_MS = REDUCED ? 200 : 400;

const STATUS_MESSAGES = [
  "Session secured",
  "Loading your profile",
  "Bringing your workspace into focus",
];

export default function InsightLens({ ready = false, failed = false, onComplete }) {
  const { theme } = useTheme();
  const logoSrc = theme === "dark" ? darkLogo : lightLogo;

  const [introDone, setIntroDone] = useState(false);
  const [holdDone, setHoldDone] = useState(false);
  const [statusIndex, setStatusIndex] = useState(0);
  const [exiting, setExiting] = useState(false);

  const readyRef = useRef(ready);
  readyRef.current = ready;
  const completedRef = useRef(false);
  const exitStartedRef = useRef(false);
  const exitTimerRef = useRef(null);
  const onCompleteRef = useRef(onComplete);

  useEffect(() => {
    onCompleteRef.current = onComplete;
  }, [onComplete]);

  const markIntroDone = useCallback(() => setIntroDone(true), []);

  // Authoritative completion: Motion fires this when the final stage finishes.
  // The timeout is only a safety net derived from the same timings, so it can
  // never fire before the animation has actually completed.
  useEffect(() => {
    const timer = window.setTimeout(markIntroDone, INTRO_FALLBACK_MS);
    return () => window.clearTimeout(timer);
  }, [markIntroDone]);

  // Advance the loading status once the initial entrance has settled.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (!readyRef.current) setStatusIndex(1);
    }, 350);
    return () => window.clearTimeout(timer);
  }, []);

  // Reflect workspace readiness in the status line once data arrives.
  useEffect(() => {
    if (ready) setStatusIndex(2);
  }, [ready]);

  // Start the 3-second hold exactly once, after the intro is fully done. The
  // timer is never restarted by unrelated re-renders (deps only change once).
  useEffect(() => {
    if (!introDone || holdDone) return undefined;
    const timer = window.setTimeout(() => setHoldDone(true), HOLD_MS);
    return () => window.clearTimeout(timer);
  }, [introDone, holdDone]);

  // Exit only once the hold is complete AND the workspace is ready, or once the
  // intro has finished and the workspace load failed (so the error UI can show).
  const canExit = (holdDone && ready) || (introDone && failed);

  useEffect(() => {
    if (!canExit || exitStartedRef.current || completedRef.current) return undefined;
    exitStartedRef.current = true;
    setExiting(true);
    exitTimerRef.current = window.setTimeout(() => {
      exitTimerRef.current = null;
      if (completedRef.current) return;
      completedRef.current = true;
      onCompleteRef.current?.();
    }, EXIT_MS);
    // Intentionally no cleanup here: once the exit starts it must finish even if
    // readiness briefly flickers. The unmount cleanup below clears the timer.
    return undefined;
  }, [canExit]);

  // Clear any pending exit timer on unmount so a stale callback cannot fire.
  useEffect(() => () => {
    if (exitTimerRef.current !== null) {
      window.clearTimeout(exitTimerRef.current);
      exitTimerRef.current = null;
    }
  }, []);

  return (
    <motion.div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-canvas"
      initial={{ opacity: 1 }}
      animate={{ opacity: exiting ? 0 : 1 }}
      transition={{ duration: EXIT_MS / 1000, ease: [0.23, 1, 0.32, 1] }}
      role="status"
      aria-live="polite"
      aria-label="Loading your KubIQ workspace"
    >
      <div className="flex flex-col items-center gap-2 px-6">
        <div className="relative h-56 w-56 sm:h-64 sm:w-64">
          {/* Orbital arcs */}
          <svg
            viewBox="-150 -150 300 300"
            className="absolute inset-0 h-full w-full"
            aria-hidden="true"
          >
            {[118, 92, 66].map((r, i) => (
              <circle
                key={r}
                cx="0"
                cy="0"
                r={r}
                fill="none"
                stroke="var(--accent)"
                strokeWidth="1"
                strokeOpacity="0.35"
                strokeDasharray={2 * Math.PI * r}
                style={{ "--arc-len": 2 * Math.PI * r }}
                className={`insight-arc insight-arc-${i}`}
              />
            ))}
            {/* Particles traveling along arcs */}
            <g className="insight-particle insight-particle-0">
              <circle r="4" fill="var(--chart-income)" />
            </g>
            <g className="insight-particle insight-particle-1">
              <circle r="4" fill="var(--chart-expenses)" />
            </g>
            <g className="insight-particle insight-particle-2">
              <circle r="4" fill="var(--chart-savings)" />
            </g>
            {/* Lens opening */}
            <g className="insight-lens-group">
              <circle
                cx="0"
                cy="0"
                r="24"
                fill="none"
                stroke="var(--accent)"
                strokeWidth="1.6"
                className="insight-lens-ring"
              />
              <circle
                cx="0"
                cy="0"
                r="24"
                fill="var(--accent-soft)"
                className="insight-lens-fill"
              />
              <rect
                x="-24"
                y="-1"
                width="48"
                height="2"
                fill="var(--accent)"
                className="insight-scan"
              />
              {/* Subtle ₹ accent inside lens */}
              <text
                x="0"
                y="2"
                fontSize="14"
                fontWeight="700"
                fill="var(--accent)"
                textAnchor="middle"
                opacity="0.6"
              >
                ₹
              </text>
            </g>
          </svg>
        </div>

        <div className="flex flex-col items-center gap-0.5 text-center">
          <motion.img
            src={logoSrc}
            alt=""
            aria-hidden="true"
            className="h-10 w-10 object-contain"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{
              duration: ENTRANCE_SECONDS,
              delay: LOGO_DELAY,
              ease: [0.23, 1, 0.32, 1],
            }}
          />
          <motion.h1
            className="text-3xl font-extrabold tracking-tight"
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{
              duration: ENTRANCE_SECONDS,
              delay: TITLE_DELAY,
              ease: [0.23, 1, 0.32, 1],
            }}
          >
            <span className="text-ink">Kub</span>
            <span className="text-brand">IQ</span>
          </motion.h1>
          <motion.p
            className="text-sm text-muted mt-0.5"
            initial={{ opacity: 0, y: 3 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{
              duration: ENTRANCE_SECONDS,
              delay: TAGLINE_DELAY,
              ease: [0.23, 1, 0.32, 1],
            }}
            onAnimationComplete={markIntroDone}
          >
            See Beyond Your Spending.
          </motion.p>
        </div>

        <motion.p
          className="text-xs font-medium text-muted -mt-1"
          key={statusIndex}
          initial={{ opacity: 0, y: 4 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.25, ease: [0.23, 1, 0.32, 1] }}
        >
          {STATUS_MESSAGES[statusIndex]}
        </motion.p>
      </div>
    </motion.div>
  );
}
