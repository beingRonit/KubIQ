import { forwardRef, useId, useRef } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Search, X } from "lucide-react";
import { cn } from "../../lib/utils.js";
import { SPRING_SNAPPY } from "../../lib/motion.js";

/**
 * Reusable accessible search field with a reserved clear-button slot so the
 * layout never shifts when the clear control appears or disappears.
 */
export const SearchField = forwardRef(function SearchField(
  { label, value, onValueChange, id, className, ...props },
  ref
) {
  const generated = useId();
  const controlId = id ?? generated;
  const reduced = useReducedMotion();
  const inputRef = useRef(null);

  const setRefs = (node) => {
    inputRef.current = node;
    if (typeof ref === "function") ref(node);
    else if (ref) ref.current = node;
  };

  // Clearing returns focus to the field, since the clear button unmounts.
  function clear() {
    onValueChange("");
    inputRef.current?.focus();
  }

  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <label htmlFor={controlId} className="text-xs font-medium text-muted">
        {label}
      </label>
      <div className="relative flex items-center">
        <Search
          width={16}
          height={16}
          aria-hidden="true"
          className="pointer-events-none absolute left-3 text-faint"
        />
        <input
          {...props}
          ref={setRefs}
          id={controlId}
          type="search"
          value={value}
          onChange={(event) => onValueChange(event.target.value)}
          className="field pl-9 pr-9"
        />
        <span className="absolute right-1.5 grid h-7 w-7 place-items-center">
          <AnimatePresence initial={false}>
            {value ? (
              <motion.button
                key="clear"
                type="button"
                onClick={clear}
                aria-label="Clear search"
                className="grid h-6 w-6 place-items-center rounded-md text-muted transition-colors hover:bg-subtle hover:text-ink"
                initial={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.8 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.8 }}
                transition={SPRING_SNAPPY}
              >
                <X width={14} height={14} aria-hidden="true" />
              </motion.button>
            ) : null}
          </AnimatePresence>
        </span>
      </div>
    </div>
  );
});

export default SearchField;
