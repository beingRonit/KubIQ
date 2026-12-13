import { useEffect, useMemo, useRef } from "react";
import {
  KUBI_VIDEO_FILES,
  MASCOT_STATES,
  kubiVideoUrl,
} from "../../chat/kubiMascot.js";

const BASE_URL = import.meta.env?.BASE_URL || "/";

const VIDEO_SOURCES = Object.freeze({
  [MASCOT_STATES.GREET]: kubiVideoUrl(MASCOT_STATES.GREET, BASE_URL),
  [MASCOT_STATES.TYPING]: kubiVideoUrl(MASCOT_STATES.TYPING, BASE_URL),
  [MASCOT_STATES.THINKING]: kubiVideoUrl(MASCOT_STATES.THINKING, BASE_URL),
  [MASCOT_STATES.SPEAKING]: kubiVideoUrl(MASCOT_STATES.SPEAKING, BASE_URL),
});

const STATE_KEYS = Object.freeze(Object.keys(KUBI_VIDEO_FILES));

/**
 * Renders the four mascot clips as persistent, preloaded <video> elements and
 * shows/plays only the active one. Keeping all four mounted prevents blank
 * frames when switching states; only the active clip is visible.
 *
 * In reduced-motion mode the active clip is held on its first frame and no
 * playback occurs. Chat timing and requests are unchanged.
 */
export default function KubiMascot({ state = MASCOT_STATES.GREET, reducedMotion = false }) {
  const greetRef = useRef(null);
  const typingRef = useRef(null);
  const thinkingRef = useRef(null);
  const speakingRef = useRef(null);

  const videoRefs = useMemo(
    () => ({
      [MASCOT_STATES.GREET]: greetRef,
      [MASCOT_STATES.TYPING]: typingRef,
      [MASCOT_STATES.THINKING]: thinkingRef,
      [MASCOT_STATES.SPEAKING]: speakingRef,
    }),
    [],
  );

  useEffect(() => {
    for (const key of STATE_KEYS) {
      const video = videoRefs[key]?.current;
      if (!video) continue;
      video.muted = true;
      if (key === state) {
        try {
          video.currentTime = 0;
        } catch {
          /* Metadata may not be ready yet; playback will start from the top. */
        }
        if (reducedMotion) {
          video.pause();
          continue;
        }
        const played = video.play();
        if (played && typeof played.catch === "function") {
          // Autoplay can be blocked before the clip is ready; the canplay
          // handler retries once the active clip is playable.
          played.catch(() => {});
        }
      } else {
        video.pause();
      }
    }
  }, [state, reducedMotion, videoRefs]);

  return (
    <div
      className="kubi-mascot-stage"
      role="img"
      aria-label="Kubi animation"
      style={{
        position: "relative",
        width: "100%",
        height: "100%",
        backgroundColor: "#FFFFFF",
        overflow: "hidden",
      }}
    >
      {STATE_KEYS.map((key) => (
        <video
          key={key}
          ref={videoRefs[key]}
          src={VIDEO_SOURCES[key]}
          muted
          playsInline
          preload="auto"
          loop={key !== MASCOT_STATES.SPEAKING}
          aria-hidden="true"
          tabIndex={-1}
          onCanPlay={(event) => {
            if (key === state && !reducedMotion) {
              const played = event.currentTarget.play();
              if (played && typeof played.catch === "function") played.catch(() => {});
            }
          }}
          onError={() => {
            // Report a missing/broken clip rather than silently showing another.
            console.error(`Kubi mascot video failed to load: ${VIDEO_SOURCES[key]}`);
          }}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "contain",
            backgroundColor: "transparent",
            border: "none",
            boxShadow: "none",
            opacity: key === state ? 1 : 0,
            pointerEvents: "none",
          }}
        />
      ))}
    </div>
  );
}
