/**
 * Shared "Unlock Spring Dropdown" motion for KubIQ.
 *
 * One spring definition keeps every custom dropdown's open/close consistent.
 * Consumers either:
 *  - render `<SpringDropdown>` (components/ui/SpringDropdown.jsx) inside an
 *    `AnimatePresence` for mount/unmount + presence-aware exit, or
 *  - use `useDropdownSpring(open, reduced)` when the surface is always mounted.
 *
 * The progress value runs 0 (closed) → 1 (open) and drives opacity, a small
 * upward offset and a subtle scale. `prefers-reduced-motion` snaps to the
 * target instead of animating.
 */
import { useEffect } from "react";
import { useSpring, useTransform } from "motion/react";

export const DROPDOWN_SPRING = { stiffness: 320, damping: 26 };
export const DROPDOWN_CLOSED = 0;
export const DROPDOWN_OPEN = 1;
export const DROPDOWN_OFFSET_Y = -6;
export const DROPDOWN_SCALE_FROM = 0.98;

/** Map a 0→1 progress MotionValue onto the shared dropdown transforms. */
export function useDropdownTransforms(progress) {
  const opacity = useTransform(progress, [DROPDOWN_CLOSED, DROPDOWN_OPEN], [0, 1]);
  const y = useTransform(progress, [DROPDOWN_CLOSED, DROPDOWN_OPEN], [DROPDOWN_OFFSET_Y, 0]);
  const scale = useTransform(progress, [DROPDOWN_CLOSED, DROPDOWN_OPEN], [DROPDOWN_SCALE_FROM, 1]);
  return { opacity, y, scale };
}

/**
 * Spring-driven dropdown progress for surfaces that stay mounted and are shown
 * or hidden by state. Returns the progress plus ready-to-bind transforms.
 */
export function useDropdownSpring(open, reduced = false) {
  const progress = useSpring(open ? DROPDOWN_OPEN : DROPDOWN_CLOSED, DROPDOWN_SPRING);

  useEffect(() => {
    const target = open ? DROPDOWN_OPEN : DROPDOWN_CLOSED;
    if (reduced) progress.jump(target);
    else progress.set(target);
  }, [open, progress, reduced]);

  return { progress, ...useDropdownTransforms(progress) };
}
