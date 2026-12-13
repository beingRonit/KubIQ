import { forwardRef, useEffect } from "react";
import { animate, motion, usePresence, useSpring } from "motion/react";
import {
  DROPDOWN_CLOSED,
  DROPDOWN_OPEN,
  DROPDOWN_SPRING,
  useDropdownTransforms,
} from "../../lib/dropdown-motion.js";

/**
 * Shared spring-driven dropdown surface.
 *
 * Render it as a direct child of an `AnimatePresence` that is toggled by the
 * dropdown's open state. It animates opacity, a small vertical offset and a
 * subtle scale with the shared spring, and keeps itself mounted until the exit
 * spring settles before telling AnimatePresence to remove it.
 *
 * While closing/closed it is inert and hidden from assistive tech, so a
 * lingering exit frame can never be focused or clicked.
 */
const SpringDropdown = forwardRef(function SpringDropdown(
  { reduced = false, style, children, ...props },
  ref
) {
  const [isPresent, safeToRemove] = usePresence();
  const progress = useSpring(reduced ? DROPDOWN_OPEN : DROPDOWN_CLOSED, DROPDOWN_SPRING);
  const { opacity, y, scale } = useDropdownTransforms(progress);

  useEffect(() => {
    if (isPresent) {
      if (reduced) progress.jump(DROPDOWN_OPEN);
      else progress.set(DROPDOWN_OPEN);
      return undefined;
    }

    if (reduced) {
      progress.jump(DROPDOWN_CLOSED);
      safeToRemove?.();
      return undefined;
    }

    const controls = animate(progress, DROPDOWN_CLOSED, {
      type: "spring",
      ...DROPDOWN_SPRING,
      onComplete: () => safeToRemove?.(),
    });
    return () => controls.stop();
  }, [isPresent, progress, reduced, safeToRemove]);

  return (
    <motion.div
      ref={ref}
      {...props}
      inert={isPresent ? undefined : ""}
      aria-hidden={isPresent ? undefined : "true"}
      style={{
        opacity,
        y,
        scale,
        pointerEvents: isPresent ? undefined : "none",
        ...style,
      }}
    >
      {children}
    </motion.div>
  );
});

export default SpringDropdown;
