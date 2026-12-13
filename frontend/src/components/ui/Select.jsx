import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, useReducedMotion } from "motion/react";
import { Check, ChevronDown } from "lucide-react";
import SpringDropdown from "./SpringDropdown.jsx";
import {
  computeMenuPosition,
  estimateMenuHeight,
  findOptionIndex,
  findTypeaheadIndex,
  normalizeOptions,
  resolveSelectLabel,
} from "../../lib/select-utils.js";

const useIsomorphicLayoutEffect =
  typeof window !== "undefined" ? useLayoutEffect : useEffect;

const TRIGGER_CLASSES =
  "inline-flex h-10 items-center gap-1.5 rounded-lg border bg-input pl-3 pr-2.5 text-sm font-medium text-ink transition-colors hover:border-[color:var(--border-strong)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2 focus-visible:ring-offset-canvas disabled:cursor-not-allowed disabled:opacity-60";

const MENU_CONTENT_CLASSES =
  "overflow-y-auto rounded-xl border border-line bg-elevated p-1 shadow-card focus:outline-none";

/**
 * Shared accessible dropdown used by every custom select in KubIQ.
 *
 * - Controlled (`value` + `onChange`) or uncontrolled (`defaultValue`).
 * - Keyboard: Up/Down/Home/End to move, Enter/Space to choose, Escape to close.
 * - `portal` renders the spring panel into `document.body` with fixed
 *   coordinates, which keeps in-table editors from being clipped by a
 *   scrolling table shell.
 */
export default function Select({
  value,
  defaultValue,
  onChange,
  options,
  placeholder = "Select",
  name,
  disabled = false,
  required = false,
  invalid = false,
  align = "start",
  portal = false,
  className = "",
  menuClassName = "",
  id,
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledBy,
  "aria-describedby": ariaDescribedBy,
}) {
  const autoId = useId();
  const triggerId = id ?? `${autoId}-trigger`;
  const valueId = `${autoId}-value`;
  const listboxId = `${autoId}-listbox`;
  const hiddenLabelId = `${autoId}-label`;

  const isControlled = value !== undefined;
  const [uncontrolledValue, setUncontrolledValue] = useState(defaultValue);
  const currentValue = isControlled ? value : uncontrolledValue;

  const items = normalizeOptions(options);
  const selectedIndex = findOptionIndex(items, currentValue);
  const selectedLabel = resolveSelectLabel(items, currentValue, placeholder);
  const reduced = Boolean(useReducedMotion());

  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [coords, setCoords] = useState(null);
  const rootRef = useRef(null);
  const triggerRef = useRef(null);
  const menuRef = useRef(null);
  const typeaheadRef = useRef({ query: "", timer: null });

  useEffect(() => {
    const typeahead = typeaheadRef.current;
    return () => {
      if (typeahead.timer !== null) clearTimeout(typeahead.timer);
    };
  }, []);

  const optionId = (index) => `${listboxId}-option-${index}`;
  const labelledBy = ariaLabelledBy
    ? [ariaLabelledBy, valueId].join(" ")
    : ariaLabel
      ? [hiddenLabelId, valueId].join(" ")
      : valueId;

  function firstEnabledIndex() {
    const index = items.findIndex((item) => !item.disabled);
    return index;
  }

  function lastEnabledIndex() {
    for (let index = items.length - 1; index >= 0; index -= 1) {
      if (!items[index].disabled) return index;
    }
    return -1;
  }

  function nextEnabledIndex(from, step) {
    for (let index = from + step; index >= 0 && index < items.length; index += step) {
      if (!items[index].disabled) return index;
    }
    return -1;
  }

  function openMenu() {
    if (disabled || !items.length) return;
    const start =
      selectedIndex >= 0 && !items[selectedIndex].disabled
        ? selectedIndex
        : firstEnabledIndex();
    setActive(start >= 0 ? start : 0);
    setOpen(true);
  }

  function closeMenu({ restoreFocus = false } = {}) {
    setOpen(false);
    if (restoreFocus) triggerRef.current?.focus();
  }

  function chooseAt(index) {
    const item = items[index];
    if (!item || item.disabled) return;
    if (!isControlled) setUncontrolledValue(item.value);
    if (!Object.is(item.value, currentValue)) onChange?.(item.value);
    closeMenu({ restoreFocus: true });
  }

  const updatePosition = useCallback(() => {
    if (!portal || typeof window === "undefined" || !triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const menuWidth = Math.max(rect.width, 176);
    const menuHeight = estimateMenuHeight(items.length);
    setCoords(
      computeMenuPosition(rect, {
        viewportWidth: window.innerWidth,
        viewportHeight: window.innerHeight,
        menuWidth,
        menuHeight,
      })
    );
  }, [portal, items.length]);

  useIsomorphicLayoutEffect(() => {
    if (open && portal) updatePosition();
  }, [open, portal, updatePosition]);

  useEffect(() => {
    if (!open || !portal) return undefined;
    window.addEventListener("scroll", updatePosition, true);
    window.addEventListener("resize", updatePosition);
    return () => {
      window.removeEventListener("scroll", updatePosition, true);
      window.removeEventListener("resize", updatePosition);
    };
  }, [open, portal, updatePosition]);

  useEffect(() => {
    if (!open) return undefined;
    if (portal && !coords) return undefined;
    menuRef.current?.focus({ preventScroll: true });
    return undefined;
  }, [open, portal, coords]);

  useEffect(() => {
    if (!open) return undefined;
    document
      .getElementById(optionId(active))
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
    return undefined;
  }, [active, listboxId, open]);

  useEffect(() => {
    if (!open) return undefined;
    const within = (target) =>
      Boolean(rootRef.current?.contains(target) || menuRef.current?.contains(target));
    const onPointerDown = (event) => {
      if (!within(event.target)) setOpen(false);
    };
    const onFocusIn = (event) => {
      if (!within(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("focusin", onFocusIn);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("focusin", onFocusIn);
    };
  }, [open]);

  function handleTriggerKeyDown(event) {
    if (disabled) return;
    if (
      event.key === "ArrowDown" ||
      event.key === "ArrowUp" ||
      event.key === "Enter" ||
      event.key === " " ||
      event.key === "Spacebar"
    ) {
      event.preventDefault();
      if (open) closeMenu({ restoreFocus: true });
      else openMenu();
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      closeMenu({ restoreFocus: true });
    }
  }

  function handleMenuKeyDown(event) {
    switch (event.key) {
      case "ArrowDown": {
        event.preventDefault();
        const next = nextEnabledIndex(active, 1);
        if (next >= 0) setActive(next);
        break;
      }
      case "ArrowUp": {
        event.preventDefault();
        const previous = nextEnabledIndex(active, -1);
        if (previous >= 0) setActive(previous);
        break;
      }
      case "Home": {
        event.preventDefault();
        const first = firstEnabledIndex();
        if (first >= 0) setActive(first);
        break;
      }
      case "End": {
        event.preventDefault();
        const last = lastEnabledIndex();
        if (last >= 0) setActive(last);
        break;
      }
      case "Enter":
      case " ":
      case "Spacebar":
        event.preventDefault();
        chooseAt(active);
        break;
      case "Escape":
        event.preventDefault();
        event.stopPropagation();
        closeMenu({ restoreFocus: true });
        break;
      case "Tab":
        setOpen(false);
        break;
      default: {
        if (
          event.key.length === 1 &&
          !event.ctrlKey &&
          !event.metaKey &&
          !event.altKey &&
          event.key.trim() !== ""
        ) {
          event.preventDefault();
          const state = typeaheadRef.current;
          if (state.timer !== null) clearTimeout(state.timer);
          state.query += event.key.toLowerCase();
          state.timer = setTimeout(() => {
            state.query = "";
            state.timer = null;
          }, 600);
          const match = findTypeaheadIndex(items, state.query, active);
          if (match >= 0) setActive(match);
        }
        break;
      }
    }
  }

  const listboxLabelledBy = ariaLabelledBy ?? (ariaLabel ? hiddenLabelId : undefined);
  const activeOptionId = items.length && active >= 0 ? optionId(active) : undefined;

  function renderOptions() {
    return items.map((item, index) => {
      const isSelected = index === selectedIndex;
      const isActive = index === active;
      const surface = isSelected ? "bg-accent-soft" : isActive ? "bg-subtle" : "";
      return (
        <div
          key={`${String(item.value)}-${index}`}
          id={optionId(index)}
          role="option"
          aria-selected={isSelected}
          aria-disabled={item.disabled || undefined}
          className={`flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-sm transition-colors ${
            item.disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer"
          } ${surface} ${isSelected || isActive ? "text-ink" : "text-muted"}`}
          onMouseDown={(event) => event.preventDefault()}
          onMouseEnter={() => {
            if (!item.disabled) setActive(index);
          }}
          onClick={() => chooseAt(index)}
        >
          <span className={isSelected ? "font-semibold" : ""}>{item.label}</span>
          {isSelected && (
            <Check
              size={14}
              strokeWidth={2.25}
              className="shrink-0 text-brand"
              aria-hidden="true"
            />
          )}
        </div>
      );
    });
  }

  const menu = (
    <SpringDropdown
      key="select-menu"
      ref={menuRef}
      reduced={reduced}
      id={listboxId}
      role="listbox"
      aria-labelledby={listboxLabelledBy}
      aria-activedescendant={activeOptionId}
      tabIndex={-1}
      onKeyDown={handleMenuKeyDown}
      className={
        portal
          ? `fixed z-[60] ${MENU_CONTENT_CLASSES} ${menuClassName}`
          : `absolute top-full z-30 mt-1.5 max-h-64 w-max min-w-full max-w-[calc(100vw_-_2rem)] ${MENU_CONTENT_CLASSES} ${
              align === "end" ? "right-0" : "left-0"
            } ${menuClassName}`
      }
      style={
        portal
          ? {
              top: coords?.top,
              left: coords?.left,
              width: coords?.width,
              maxHeight: coords?.maxHeight,
              visibility: coords ? "visible" : "hidden",
              transformOrigin: coords?.placement === "top" ? "bottom left" : "top left",
            }
          : {
              transformOrigin: align === "end" ? "top right" : "top left",
            }
      }
    >
      {renderOptions()}
    </SpringDropdown>
  );

  return (
    <div ref={rootRef} className="relative inline-block">
      {ariaLabel && !ariaLabelledBy && (
        <span id={hiddenLabelId} className="sr-only">
          {ariaLabel}
        </span>
      )}
      {name && (
        <input
          type="hidden"
          name={name}
          value={currentValue == null ? "" : String(currentValue)}
          disabled={disabled}
        />
      )}
      <button
        ref={triggerRef}
        id={triggerId}
        type="button"
        disabled={disabled}
        className={`${TRIGGER_CLASSES} ${invalid ? "border-negative" : "border-line"} ${className}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listboxId : undefined}
        aria-labelledby={labelledBy}
        aria-describedby={ariaDescribedBy}
        aria-required={required || undefined}
        aria-invalid={invalid || undefined}
        onClick={() => (open ? closeMenu({ restoreFocus: true }) : openMenu())}
        onKeyDown={handleTriggerKeyDown}
      >
        <span id={valueId} className="truncate">
          {selectedLabel}
        </span>
        <ChevronDown
          size={16}
          strokeWidth={1.75}
          aria-hidden="true"
          className={`shrink-0 text-muted transition-transform duration-200 ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>

      {portal && typeof document !== "undefined"
        ? createPortal(
            <AnimatePresence>{open && menu}</AnimatePresence>,
            document.body
          )
        : !portal && <AnimatePresence>{open && menu}</AnimatePresence>}
    </div>
  );
}
