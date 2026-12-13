/**
 * Shared motion presets for app-owned animated surfaces (search fields,
 * expandable cards, popovers, selection menus). One spring definition keeps
 * timing and easing consistent across the product. Components must honour
 * `prefers-reduced-motion`; MotionConfig reducedMotion="user" in main.jsx
 * handles motion/react animations, and the global CSS rule handles transitions.
 */
export const SPRING = { type: "spring", stiffness: 320, damping: 26 };
export const SPRING_SOFT = { type: "spring", stiffness: 260, damping: 24 };
export const SPRING_SNAPPY = { type: "spring", stiffness: 380, damping: 30 };
export const EASE_OUT = [0.23, 1, 0.32, 1];
