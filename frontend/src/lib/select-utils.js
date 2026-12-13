/**
 * Pure helpers shared by the custom Select control.
 *
 * Kept free of React/JSX so the value/label resolution and the floating menu
 * geometry can be unit tested without a DOM.
 */

const ITEM_HEIGHT = 38;
const MENU_PADDING = 8;
const MENU_MAX_HEIGHT = 256;

/**
 * Accept either `{ value, label, disabled }` objects or bare primitives and
 * return a stable, render-friendly option list. Raw values are preserved so a
 * numeric select keeps numeric values (e.g. forecast horizons).
 */
export function normalizeOptions(options) {
  if (!Array.isArray(options)) return [];
  return options.map((option) => {
    if (option && typeof option === "object") {
      const value = option.value;
      const label = option.label ?? (value == null ? "" : String(value));
      return { value, label: String(label), disabled: Boolean(option.disabled) };
    }
    return { value: option, label: option == null ? "" : String(option), disabled: false };
  });
}

export function findOptionIndex(options, value) {
  return options.findIndex((option) => Object.is(option.value, value));
}

/**
 * Find the next enabled option whose label starts with `query` (case-insensitive),
 * wrapping around from `startIndex`. When `query` is a repeated single character
 * (e.g. pressing "s" multiple times), advance from `startIndex + 1` so users can
 * cycle through matching options.
 */
export function findTypeaheadIndex(options, query, startIndex = -1) {
  const normalized = typeof query === "string" ? query.trim().toLowerCase() : "";
  if (!normalized || !Array.isArray(options) || !options.length) return -1;

  const isSingleChar = normalized.length === 1;
  const offset = isSingleChar ? startIndex + 1 : Math.max(0, startIndex);

  for (let step = 0; step < options.length; step += 1) {
    const index = (offset + step + options.length) % options.length;
    const option = options[index];
    if (!option.disabled && option.label.toLowerCase().startsWith(normalized)) {
      return index;
    }
  }
  return -1;
}

/** Visible trigger text: selected option label, then placeholder, then raw value. */
export function resolveSelectLabel(options, value, placeholder) {
  const index = findOptionIndex(options, value);
  if (index >= 0) return options[index].label;
  if (placeholder != null) return placeholder;
  return value == null ? "" : String(value);
}

export function estimateMenuHeight(optionCount) {
  return Math.min(MENU_MAX_HEIGHT, Math.max(0, optionCount) * ITEM_HEIGHT + MENU_PADDING);
}

function clamp(value, min, max) {
  return Math.min(Math.max(value, min), Math.max(min, max));
}

/**
 * Place a fixed-position menu next to a trigger rect.
 *
 * Returns viewport coordinates plus the height budget for the open side. The
 * menu flips above only when it fits better there, and is clamped so it can
 * never overflow the viewport horizontally.
 */
export function computeMenuPosition(
  rect,
  {
    viewportWidth,
    viewportHeight,
    menuWidth,
    menuHeight,
    gap = 6,
    margin = 8,
  }
) {
  const maxViewportWidth = Math.max(0, viewportWidth - margin * 2);
  const width = Math.min(Math.max(menuWidth, 0), maxViewportWidth);
  const desiredHeight = Math.min(
    Math.max(menuHeight, 0),
    Math.max(0, viewportHeight - margin * 2)
  );

  const spaceBelow = Math.max(0, viewportHeight - rect.bottom - gap - margin);
  const spaceAbove = Math.max(0, rect.top - gap - margin);
  const placement =
    spaceBelow < desiredHeight && spaceAbove > spaceBelow ? "top" : "bottom";
  const availableHeight = placement === "bottom" ? spaceBelow : spaceAbove;
  const maxHeight = Math.min(desiredHeight, availableHeight);

  const top =
    placement === "bottom"
      ? Math.min(rect.bottom + gap, viewportHeight - margin - maxHeight)
      : Math.max(margin, rect.top - gap - maxHeight);
  const left = clamp(rect.left, margin, viewportWidth - margin - width);

  return { placement, top, left, width, maxHeight };
}
