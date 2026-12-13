"use client";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { AnimatePresence, animate, motion, useIsPresent, useMotionValue, useReducedMotion, useTransform } from "motion/react";
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import { motionTokens } from "../lib/motion-tokens";
import { useToday } from "../lib/use-today";
import styles from "./date-range-picker.module.css";
import SpringDropdown from "../../ui/SpringDropdown.jsx";
const DAY = 864e5;
const startOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
const monthStart = (date) => new Date(date.getFullYear(), date.getMonth(), 1);
const monthEnd = (date) => new Date(date.getFullYear(), date.getMonth() + 1, 0);
const addDays = (date, amount) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + amount);
const addMonths = (date, amount) => new Date(date.getFullYear(), date.getMonth() + amount, 1);
const shiftMonths = (date, amount) => new Date(date.getFullYear(), date.getMonth() + amount, Math.min(date.getDate(), new Date(date.getFullYear(), date.getMonth() + amount + 1, 0).getDate()));
const dayDiff = (a, b) => Math.round((startOfDay(a).getTime() - startOfDay(b).getTime()) / DAY);
const monthDiff = (a, b) => (a.getFullYear() - b.getFullYear()) * 12 + a.getMonth() - b.getMonth();
const sameDay = (a, b) => Boolean(a && b && dayDiff(a, b) === 0);
const keyOf = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
const fromKey = (key) => {
  const [year, month, day] = key.split("-").map(Number);
  return new Date(year, month - 1, day);
};
const ordered = (a, b) => dayDiff(a, b) <= 0 ? { start: a, end: b } : { start: b, end: a };
const sameRange = (a, b) => Boolean(a && b && sameDay(a.start, b.start) && sameDay(a.end, b.end));
const clampDate = (date, min, max) => min && dayDiff(date, min) < 0 ? startOfDay(min) : max && dayDiff(date, max) > 0 ? startOfDay(max) : date;
export const defaultDateRangePresets = [
  { label: "Today", range: (today) => ({ start: today, end: today }) },
  { label: "Yesterday", range: (today) => ({ start: addDays(today, -1), end: addDays(today, -1) }) },
  { label: "Last 7 days", range: (today) => ({ start: addDays(today, -6), end: today }) },
  { label: "Last 30 days", range: (today) => ({ start: addDays(today, -29), end: today }) },
  { label: "This month", range: (today) => ({ start: monthStart(today), end: today }) },
  { label: "Last month", range: (today) => ({ start: addMonths(today, -1), end: monthEnd(addMonths(today, -1)) }) },
  { label: "This quarter", range: (today) => ({ start: new Date(today.getFullYear(), Math.floor(today.getMonth() / 3) * 3, 1), end: today }) },
  { label: "Year to date", range: (today) => ({ start: new Date(today.getFullYear(), 0, 1), end: today }) }
];
export { useToday } from "../lib/use-today";
const noop = () => () => {
};
function useReducedFlag() {
  const hydrated = useSyncExternalStore(noop, () => true, () => false);
  return !!useReducedMotion() && hydrated;
}
const { blur } = motionTokens;
const enterEase = [...motionTokens.ease.enter];
const standardEase = [...motionTokens.ease.standard];
const physical = (visualDuration, bounce) => {
  const root = 2 * Math.PI / (visualDuration * 1.2);
  return { type: "spring", stiffness: root * root, damping: 2 * (1 - bounce) * root, mass: 1 };
};
const { smooth, morph, snappy } = motionTokens.spring;
const GROW = physical(smooth.visualDuration, 0), SHRINK = physical(snappy.visualDuration, 0), STRETCH = physical(morph.visualDuration, 0), GLIDE = physical(morph.visualDuration, 0), SLIDE = physical(smooth.visualDuration, 0);
const TRIGGER_RADIUS = 18, PANEL_RADIUS = 26, WIDE_CELL = 36, WIDE_MIN = 712, EDGE = 8;
const roll = {
  enter: (direction) => ({ opacity: 0, y: `${direction * 0.45}em`, filter: `blur(${blur.subtle}px)` }),
  center: { opacity: 1, y: "0em", filter: "blur(0px)", transition: { duration: motionTokens.duration.standard, ease: enterEase } },
  exit: (direction) => ({ opacity: 0, y: `${direction * -0.45}em`, filter: `blur(${blur.subtle}px)`, transition: { duration: motionTokens.duration.fast, ease: standardEase } })
};
const fade = { enter: { opacity: 0 }, center: { opacity: 1, y: "0em", filter: "blur(0px)", transition: { duration: motionTokens.duration.instant } }, exit: { opacity: 0, transition: { duration: 0.08 } } };
const slide = {
  enter: (direction) => ({ opacity: 0, x: direction * 48 }),
  center: { opacity: 1, x: 0, transition: { x: SLIDE, opacity: { duration: motionTokens.duration.standard, ease: enterEase } } },
  exit: (direction) => ({ opacity: 0, x: direction * -36, transition: { x: SLIDE, opacity: { duration: motionTokens.duration.fast, ease: standardEase } } })
};
function Rolling({ text, direction, reduced }) {
  const words = text.split(/\s+/).filter(Boolean);
  return <span className={styles.rolling} aria-hidden="true">
    {words.map((word, index) => <span key={index} className={styles.word}>
      <AnimatePresence initial={false} mode="popLayout" custom={direction}>
        <motion.span key={word} className={styles.wordInner} custom={direction} variants={reduced ? fade : roll} initial="enter" animate="center" exit="exit">{word}</motion.span>
      </AnimatePresence>
    </span>)}
  </span>;
}
function useDirection(range) {
  const time = range ? range.start.getTime() * 2 + range.end.getTime() : null;
  const [previous, setPrevious] = useState(time);
  const [direction, setDirection] = useState(1);
  if (time !== previous) {
    setPrevious(time);
    setDirection(time === null || previous === null || time >= previous ? 1 : -1);
  }
  return direction;
}
const cellIn = (date, first) => {
  const index = dayDiff(date, first);
  return { row: Math.floor(index / 7), col: index % 7 };
};
function Bar({ row, segment, reduced }) {
  const left = useMotionValue(segment?.left ?? 0), width = useMotionValue(segment?.width ?? 0), opacity = useMotionValue(segment ? 1 : 0);
  const leftPct = useTransform(left, (value) => `${value}%`), widthPct = useTransform(width, (value) => `${value}%`);
  const wasEmpty = useRef(!segment);
  useLayoutEffect(() => {
    if (!segment) {
      wasEmpty.current = true;
      animate(opacity, 0, { duration: reduced ? 0 : motionTokens.duration.exit });
      return;
    }
    if (wasEmpty.current || reduced) {
      left.jump(segment.left);
      width.jump(segment.width);
    } else {
      animate(left, segment.left, STRETCH);
      animate(width, segment.width, STRETCH);
    }
    wasEmpty.current = false;
    animate(opacity, 1, { duration: reduced ? 0 : motionTokens.duration.fast });
  }, [left, opacity, reduced, segment, width]);
  return <motion.span className={styles.bar} style={{ left: leftPct, width: widthPct, opacity, top: `calc(${row} * var(--cell) + 3px)` }} />;
}
function Thumb({ cell, reduced }) {
  const x = useMotionValue(cell?.col ?? 0), y = useMotionValue(cell?.row ?? 0), opacity = useMotionValue(cell ? 1 : 0), scale = useMotionValue(cell ? 1 : 0.8);
  const transform = useTransform(() => `translate(${x.get() * 100}%, ${y.get() * 100}%) scale(${scale.get()})`);
  const hidden = useRef(!cell);
  useLayoutEffect(() => {
    if (!cell) {
      hidden.current = true;
      animate(opacity, 0, { duration: reduced ? 0 : motionTokens.duration.instant });
      animate(scale, 0.8, { duration: reduced ? 0 : motionTokens.duration.instant });
      return;
    }
    if (hidden.current || reduced) {
      x.jump(cell.col);
      y.jump(cell.row);
    } else {
      animate(x, cell.col, GLIDE);
      animate(y, cell.row, GLIDE);
    }
    hidden.current = false;
    animate(opacity, 1, { duration: reduced ? 0 : motionTokens.duration.fast });
    animate(scale, 1, reduced ? { duration: 0 } : GLIDE);
  }, [cell, opacity, reduced, scale, x, y]);
  return <motion.span className={styles.thumb} style={{ transform, opacity }} />;
}
function Month({ month, range, tabbable, today, minDate, maxDate, weekStartsOn, reduced, instant = false, formatters, onPick, onHover, onKey, onFocusDay, idBase }) {
  const first = useMemo(() => addDays(month, -((month.getDay() - weekStartsOn + 7) % 7)), [month, weekStartsOn]);
  const rows = useMemo(() => Array.from({ length: 6 }, (_, row) => Array.from({ length: 7 }, (_2, col) => addDays(first, row * 7 + col))), [first]);
  const titleId = `${idBase}-${keyOf(month)}`;
  const inMonth = (date) => monthDiff(date, month) === 0;
  const lo = range?.start, hi = range?.end;
  const loKey = lo ? keyOf(lo) : "", hiKey = hi ? keyOf(hi) : "";
  const segments = useMemo(() => {
    if (!loKey || !hiKey) return rows.map(() => null);
    const start = fromKey(loKey), end = fromKey(hiKey);
    const unit = 100 / 7;
    const colOf = (date) => dayDiff(date, first) % 7;
    return rows.map((row) => {
      const days = row.filter((date) => monthDiff(date, month) === 0);
      if (!days.length) return null;
      const rowFirst = days[0], rowLast = days[days.length - 1];
      const from = dayDiff(start, rowFirst) > 0 ? start : rowFirst, to = dayDiff(end, rowLast) < 0 ? end : rowLast;
      if (dayDiff(from, to) <= 0) {
        const a = colOf(from), b = colOf(to);
        return { left: a * unit, width: (b - a + 1) * unit };
      }
      if (dayDiff(rowLast, start) < 0) return { left: (colOf(rowLast) + 1) * unit, width: 0 };
      return { left: colOf(rowFirst) * unit, width: 0 };
    });
  }, [first, hiKey, loKey, month, rows]);
  const startCell = useMemo(() => loKey && monthDiff(fromKey(loKey), month) === 0 ? cellIn(fromKey(loKey), first) : null, [loKey, month, first]);
  const endCell = useMemo(() => hiKey && hiKey !== loKey && monthDiff(fromKey(hiKey), month) === 0 ? cellIn(fromKey(hiKey), first) : null, [hiKey, loKey, month, first]);
  return <div className={styles.month}>
    <p id={titleId} className={styles.monthTitle}>{formatters.title.format(month)}</p>
    <div role="grid" aria-labelledby={titleId} className={styles.grid}>
      <div role="row" className={styles.weekdays}>
        {rows[0].map((date) => <span key={date.getDay()} role="columnheader" aria-label={formatters.weekdayLong.format(date)}>{formatters.weekday.format(date).slice(0, 2)}</span>)}
      </div>
      <div className={styles.weeks}>
        <span className={styles.layer} aria-hidden="true">
          {segments.map((segment, row) => <Bar key={row} row={row} segment={segment} reduced={reduced || instant} />)}
          <Thumb cell={startCell} reduced={reduced || instant} />
          <Thumb cell={endCell} reduced={reduced || instant} />
        </span>
        {rows.map((row, index) => <div key={index} role="row" className={styles.week}>
          {row.map((date) => {
    if (!inMonth(date)) return <span key={keyOf(date)} role="gridcell" className={styles.blank} />;
    const key = keyOf(date);
    const disabled = Boolean(minDate && dayDiff(date, minDate) < 0 || maxDate && dayDiff(date, maxDate) > 0);
    const inRange = Boolean(lo && hi && dayDiff(date, lo) >= 0 && dayDiff(date, hi) <= 0);
    const edge = sameDay(date, lo) || sameDay(date, hi);
    const isToday = sameDay(date, today);
    return <span key={key} role="gridcell" aria-selected={inRange} className={styles.cell}>
              <button
      type="button"
      className={styles.day}
      data-date={key}
      data-edge={edge || void 0}
      data-range={inRange || void 0}
      data-today={isToday || void 0}
      tabIndex={key === tabbable ? 0 : -1}
      disabled={disabled}
      aria-current={isToday ? "date" : void 0}
      aria-label={formatters.day.format(date)}
      onClick={() => onPick(date)}
      onPointerEnter={() => {
        if (!disabled) onHover(date);
      }}
      onFocus={() => onFocusDay(date)}
      onKeyDown={(event) => onKey(event, date)}
    >
                <span>{date.getDate()}</span>
              </button>
            </span>;
  })}
        </div>)}
      </div>
    </div>
  </div>;
}
function Months({ children, direction, reduced }) {
  const present = useIsPresent();
  return <motion.div
    className={styles.months}
    data-current={present || void 0}
    inert={!present || void 0}
    custom={direction}
    variants={reduced ? fade : slide}
    initial="enter"
    animate="center"
    exit="exit"
  >{children}</motion.div>;
}
export function DateRangePicker({ value, defaultValue = null, onChange, label = "Date range", placeholder = "Select dates", presets = defaultDateRangePresets, minDate, maxDate, weekStartsOn = 0, locale = "en-US", months = "auto", boundary, className }) {
  const reduced = useReducedFlag();
  const today = useToday();
  const uid = useId();
  const [inner, setInner] = useState(defaultValue);
  const committed = value !== void 0 ? value : inner;
  const [open, setOpen] = useState(false);
  const [compact, setCompact] = useState(false);
  const [panelWidth, setPanelWidth] = useState(0);
  const [view, setView] = useState(() => monthStart(committed?.end ?? new Date(2e3, 0, 1)));
  const [direction, setDirection] = useState(1);
  const [draft, setDraft] = useState(committed);
  const [anchor, setAnchor] = useState(null);
  const [hover, setHover] = useState(null);
  const [keyed, setKeyed] = useState(false);
  const [focusKey, setFocusKey] = useState("");
  const formatters = useMemo(() => ({
    label: new Intl.DateTimeFormat(locale, { month: "short", day: "numeric", year: "numeric" }),
    title: new Intl.DateTimeFormat(locale, { month: "long", year: "numeric" }),
    day: new Intl.DateTimeFormat(locale, { weekday: "long", month: "long", day: "numeric", year: "numeric" }),
    weekday: new Intl.DateTimeFormat(locale, { weekday: "short" }),
    weekdayLong: new Intl.DateTimeFormat(locale, { weekday: "long" })
  }), [locale]);
  const format = useCallback((range) => !range ? placeholder : sameDay(range.start, range.end) ? formatters.label.format(range.start) : formatters.label.formatRange(range.start, range.end), [formatters, placeholder]);
  const count = compact ? 1 : 2;
  const visible = useMemo(() => Array.from({ length: count }, (_, index) => addMonths(view, index)), [count, view]);
  const shown = anchor ? ordered(anchor, hover ?? anchor) : draft;
  const activePreset = today && !anchor ? presets.findIndex((preset) => sameRange(preset.range(today), draft)) : -1;
  const days = shown ? dayDiff(shown.end, shown.start) + 1 : 0;
  const committedDirection = useDirection(committed);
  const shownDirection = useDirection(shown);
  const rootRef = useRef(null);
  const triggerRef = useRef(null);
  const panelRef = useRef(null);
  const railRef = useRef(null);
  const pendingFocus = useRef(null);
  const width = useMotionValue("100%"), height = useMotionValue("100%"), radius = useMotionValue(TRIGGER_RADIUS), x = useMotionValue(0), rootWidth = useMotionValue("auto");
  const sizes = useRef({ trigger: { w: 0, h: 0 }, panel: null });
  const live = useRef({ open: false, reduced: false, ready: false });
  const queued = useRef(false);
  const boundaryRef = useRef(boundary);
  useLayoutEffect(() => {
    boundaryRef.current = boundary;
  }, [boundary]);
  const bounds = useCallback(() => {
    const element = boundaryRef.current?.();
    const viewport = { left: 0, right: document.documentElement.clientWidth };
    if (!element) return viewport;
    const rect = element.getBoundingClientRect();
    return { left: Math.max(viewport.left, rect.left), right: Math.min(viewport.right, rect.right) };
  }, []);
  const update = useCallback(() => {
    queued.current = false;
    const { trigger, panel } = sizes.current, state = live.current;
    if (!trigger.w) return;
    const openPanel2 = state.open && panel ? panel : null;
    const target = openPanel2 ?? trigger;
    let offset = 0;
    if (openPanel2 && rootRef.current) {
      const rect = rootRef.current.getBoundingClientRect(), box = bounds();
      offset = Math.min(0, box.right - EDGE - (rect.left + openPanel2.w));
      offset = Math.max(offset, box.left + EDGE - rect.left);
    }
    const r = openPanel2 ? PANEL_RADIUS : TRIGGER_RADIUS;
    if (!state.ready || state.reduced) {
      width.jump(target.w);
      height.jump(target.h);
      radius.jump(r);
      x.jump(offset);
      rootWidth.jump(trigger.w);
      state.ready = true;
      return;
    }
    const spring = openPanel2 ? GROW : state.open ? GROW : SHRINK;
    animate(width, target.w, spring);
    animate(height, target.h, spring);
    animate(radius, r, spring);
    animate(x, offset, spring);
    animate(rootWidth, trigger.w, motionTokens.spring.morph);
  }, [bounds, height, radius, rootWidth, width, x]);
  const schedule = useCallback(() => {
    if (queued.current) return;
    queued.current = true;
    queueMicrotask(update);
  }, [update]);
  useLayoutEffect(() => {
    live.current.open = open;
    live.current.reduced = reduced;
    if (!open) sizes.current.panel = null;
    schedule();
  }, [open, reduced, schedule]);
  useLayoutEffect(() => {
    const node = triggerRef.current;
    if (!node) return;
    const read = () => {
      sizes.current.trigger = { w: node.offsetWidth, h: node.offsetHeight };
      schedule();
    };
    read();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(read);
    observer.observe(node);
    return () => observer.disconnect();
  }, [schedule]);
  useLayoutEffect(() => {
    const node = panelRef.current;
    if (!open || !node) return;
    const read = () => {
      sizes.current.panel = { w: node.offsetWidth, h: node.offsetHeight };
      schedule();
    };
    read();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(read);
    observer.observe(node);
    return () => observer.disconnect();
  }, [open, schedule]);
  useEffect(() => {
    if (!open) return;
    const frame = requestAnimationFrame(() => {
      const node = panelRef.current;
      if (!node) return;
      const rect = node.getBoundingClientRect();
      const overflow = rect.bottom - (window.innerHeight - EDGE);
      if (overflow <= 0) return;
      window.scrollBy({ top: Math.min(overflow, Math.max(0, rect.top - EDGE)), behavior: reduced ? "instant" : "smooth" });
    });
    return () => cancelAnimationFrame(frame);
  }, [open, reduced]);
  useEffect(() => {
    if (open) return;
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    if (rect.bottom < 0 || rect.top > window.innerHeight) trigger.scrollIntoView({ block: "center", behavior: reduced ? "instant" : "smooth" });
  }, [open, reduced]);
  const measureLayout = useCallback(() => {
    const box = bounds();
    const available = Math.max(0, box.right - box.left - EDGE * 2);
    const single = months === 1 || months === "auto" && available < WIDE_MIN;
    return { single, width: Math.min(352, available) };
  }, [bounds, months]);
  useEffect(() => {
    if (!open) return;
    const onResize = () => {
      const next = measureLayout();
      setCompact(next.single);
      setPanelWidth(next.width);
      schedule();
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [measureLayout, open, schedule]);
  const viewFor = (range, single, fallback) => {
    const end = monthStart(range?.end ?? fallback);
    return single ? end : addMonths(end, -1);
  };
  const openPanel = () => {
    if (!today) return;
    const layout = measureLayout();
    setCompact(layout.single);
    setPanelWidth(layout.width);
    setDraft(committed);
    setAnchor(null);
    setHover(null);
    setView(viewFor(committed, layout.single, today));
    setDirection(0);
    setFocusKey(keyOf(committed?.start ?? today));
    pendingFocus.current = "day";
    setOpen(true);
  };
  const close = useCallback((focus) => {
    if (focus) pendingFocus.current = "trigger";
    setDirection(0);
    setOpen(false);
    setAnchor(null);
    setHover(null);
  }, []);
  const apply = () => {
    const next = anchor ? { start: anchor, end: anchor } : draft;
    if (!next) return;
    if (value === void 0) setInner(next);
    onChange?.(next);
    close(true);
  };
  useLayoutEffect(() => {
    const target = pendingFocus.current;
    if (!target) return;
    if (target === "trigger" && !open) {
      pendingFocus.current = null;
      triggerRef.current?.focus({ preventScroll: true });
      return;
    }
    if (target === "day" && open) {
      const node = panelRef.current?.querySelector(`[data-current] [data-date="${focusKey}"]`);
      if (node) {
        pendingFocus.current = null;
        node.focus({ preventScroll: true });
      }
    }
  }, [focusKey, open, view, compact]);
  useEffect(() => {
    if (!open) return;
    const down = (event) => {
      if (!rootRef.current?.contains(event.target)) close(false);
    };
    document.addEventListener("pointerdown", down);
    return () => document.removeEventListener("pointerdown", down);
  }, [close, open]);
  const onRootKey = (event) => {
    if (event.key === "Escape" && open) {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    }
  };
  const onRootBlur = (event) => {
    const next = event.relatedTarget;
    if (open && next && !event.currentTarget.contains(next)) close(false);
  };
  const goTo = (next) => {
    const delta = monthDiff(next, view);
    if (!delta) return;
    setDirection(Math.sign(delta));
    setView(next);
  };
  const reveal = (range) => {
    const first = view, last = addMonths(view, count - 1);
    if (monthDiff(range.start, first) >= 0 && monthDiff(range.end, last) <= 0) return;
    goTo(viewFor(range, compact, range.end));
  };
  const pick = (date) => {
    setFocusKey(keyOf(date));
    if (!anchor) {
      setAnchor(date);
      setHover(date);
      return;
    }
    setDraft(ordered(anchor, date));
    setAnchor(null);
    setHover(null);
  };
  const choosePreset = (preset) => {
    if (!today) return;
    const range = preset.range(today);
    setDraft(range);
    setAnchor(null);
    setHover(null);
    setFocusKey(keyOf(range.start));
    reveal(range);
  };
  const onDayKey = (event, date) => {
    const weekday = (date.getDay() - weekStartsOn + 7) % 7;
    const moves = {
      ArrowLeft: () => addDays(date, -1),
      ArrowRight: () => addDays(date, 1),
      ArrowUp: () => addDays(date, -7),
      ArrowDown: () => addDays(date, 7),
      Home: () => addDays(date, -weekday),
      End: () => addDays(date, 6 - weekday),
      PageUp: () => shiftMonths(date, event.shiftKey ? -12 : -1),
      PageDown: () => shiftMonths(date, event.shiftKey ? 12 : 1)
    };
    const move = moves[event.key];
    if (!move) return;
    event.preventDefault();
    const next = clampDate(move(), minDate, maxDate);
    setFocusKey(keyOf(next));
    setKeyed(true);
    if (anchor) setHover(next);
    pendingFocus.current = "day";
    const first = view, last = addMonths(view, count - 1);
    if (monthDiff(next, first) < 0) goTo(monthStart(next));
    else if (monthDiff(next, last) > 0) goTo(addMonths(monthStart(next), -(count - 1)));
  };
  const onRailKey = (event) => {
    const keys = compact ? ["ArrowLeft", "ArrowRight"] : ["ArrowUp", "ArrowDown"];
    if (!keys.includes(event.key)) return;
    const buttons = Array.from(event.currentTarget.querySelectorAll("[data-preset]"));
    const at = buttons.indexOf(document.activeElement);
    if (at < 0) return;
    event.preventDefault();
    buttons[(at + (event.key === keys[1] ? 1 : -1) + buttons.length) % buttons.length]?.focus();
  };
  const tabbable = useMemo(() => {
    const onScreen = (date) => visible.some((month) => monthDiff(date, month) === 0);
    if (focusKey && onScreen(fromKey(focusKey))) return focusKey;
    if (shown && onScreen(shown.start)) return keyOf(shown.start);
    return keyOf(visible[0]);
  }, [focusKey, shown, visible]);
  const gx = useMotionValue(0), gy = useMotionValue(0), gw = useMotionValue(0), gh = useMotionValue(0), go = useMotionValue(0);
  useLayoutEffect(() => {
    const rail = railRef.current;
    const node = activePreset < 0 ? null : rail?.querySelector(`[data-preset="${activePreset}"]`);
    if (!rail || !node) {
      animate(go, 0, { duration: reduced ? 0 : motionTokens.duration.exit });
      return;
    }
    const place = [node.offsetLeft, node.offsetTop, node.offsetWidth, node.offsetHeight];
    if (go.get() < 0.05 || reduced) {
      gx.jump(place[0]);
      gy.jump(place[1]);
      gw.jump(place[2]);
      gh.jump(place[3]);
    } else {
      animate(gx, place[0], GLIDE);
      animate(gy, place[1], GLIDE);
      animate(gw, place[2], GLIDE);
      animate(gh, place[3], GLIDE);
    }
    animate(go, 1, { duration: reduced ? 0 : motionTokens.duration.fast });
    if (compact && (node.offsetLeft < rail.scrollLeft || node.offsetLeft + node.offsetWidth > rail.scrollLeft + rail.clientWidth)) {
      rail.scrollTo({ left: node.offsetLeft - 12, behavior: reduced ? "auto" : "smooth" });
    }
  }, [activePreset, compact, go, gh, gw, gx, gy, open, reduced]);
  const committedText = format(committed);
  const shownText = shown ? format(shown) : "No dates";
  const countText = shown ? `${days} ${days === 1 ? "day" : "days"}` : "";
  const status = !open ? "" : anchor ? `Start ${formatters.label.format(anchor)}. Choose an end date.` : shown ? `${shownText}, ${countText}` : "";
  const layoutId = reduced ? void 0 : `${uid}-value`;
  const cellSize = compact && panelWidth ? Math.max(32, Math.min(42, Math.floor((panelWidth - 24) / 7))) : WIDE_CELL;
  const quiet = open ? reduced ? { opacity: 0 } : { opacity: 0, filter: `blur(${blur.subtle}px)` } : { opacity: 1, filter: "blur(0px)" };
  const quietTransition = open ? { duration: motionTokens.duration.instant, ease: standardEase } : { duration: motionTokens.duration.standard, ease: enterEase, delay: reduced ? 0 : 0.1 };
  return <motion.div ref={rootRef} className={[styles.root, className].filter(Boolean).join(" ")} style={{ width: rootWidth }} data-open={open || void 0} onKeyDown={onRootKey} onBlur={onRootBlur}>
    {
    /* The trigger stays in place under the panel. Its icons fade, while the value itself flies to the panel footer and back. */
  }
    <button
    ref={triggerRef}
    type="button"
    className={styles.trigger}
    aria-haspopup="dialog"
    aria-expanded={open}
    aria-controls={open ? `${uid}-panel` : void 0}
    aria-label={`${label}: ${committedText}`}
    disabled={!today}
    inert={open || void 0}
    onClick={openPanel}
  >
      <motion.span className={styles.triggerIcon} initial={false} animate={quiet} transition={quietTransition}><CalendarDays size={16} strokeWidth={1.75} aria-hidden="true" /></motion.span>
      {open || !layoutId ? <motion.span key="resting" className={styles.value} data-empty={!committed || void 0} initial={false} animate={open ? { opacity: 0 } : { opacity: 1 }} transition={quietTransition}>
          <Rolling text={committedText} direction={committedDirection} reduced={reduced} />
        </motion.span> : <motion.span key="shared" layoutId={layoutId} layout="position" className={styles.value} data-empty={!committed || void 0} transition={SHRINK}>
          <Rolling text={committedText} direction={committedDirection} reduced={reduced} />
        </motion.span>}
      <motion.span className={styles.chevron} initial={false} animate={quiet} transition={quietTransition}><ChevronDown size={16} strokeWidth={1.75} aria-hidden="true" /></motion.span>
    </button>

    <motion.div className={styles.surface} style={{ width, height, borderRadius: radius, x }}>
      <AnimatePresence>
        {open && today && <SpringDropdown
    key="panel"
    ref={panelRef}
    reduced={reduced}
    id={`${uid}-panel`}
    className={styles.panel}
    role="dialog"
    aria-label={label}
    data-compact={compact || void 0}
    style={{ "--cell": `${cellSize}px`, width: compact && panelWidth ? panelWidth : void 0 }}
  >
          <div className={styles.body}>
            <div ref={railRef} className={styles.rail} role="group" aria-label="Presets" onKeyDown={onRailKey}>
              <motion.span className={styles.railHighlight} style={{ x: gx, y: gy, width: gw, height: gh, opacity: go }} aria-hidden="true" />
              {presets.map((preset, index) => <button
    key={preset.label}
    type="button"
    className={styles.preset}
    data-preset={index}
    aria-pressed={index === activePreset}
    onClick={() => choosePreset(preset)}
  >{preset.label}</button>)}
            </div>

            <div className={styles.calendars} onPointerLeave={() => {
    if (anchor) setHover(null);
  }}>
              <button
    type="button"
    className={styles.navButton}
    data-side="prev"
    aria-label="Previous month"
    onClick={() => goTo(addMonths(view, -1))}
    disabled={Boolean(minDate && monthDiff(view, minDate) <= 0)}
  ><ChevronLeft size={16} strokeWidth={1.75} aria-hidden="true" /></button>
              <button
    type="button"
    className={styles.navButton}
    data-side="next"
    aria-label="Next month"
    onClick={() => goTo(addMonths(view, 1))}
    disabled={Boolean(maxDate && monthDiff(addMonths(view, count - 1), maxDate) >= 0)}
  ><ChevronRight size={16} strokeWidth={1.75} aria-hidden="true" /></button>
              {
    /* The viewport keeps a fixed six-week height and stacks the leaving and arriving months in one cell, so the panel never resizes mid-slide. */
  }
              <div className={styles.viewport}>
                <AnimatePresence initial={false} custom={direction}>
                  <Months key={`${keyOf(view)}-${count}`} direction={direction} reduced={reduced}>
                    {visible.map((month) => <Month
    key={keyOf(month)}
    month={month}
    range={shown}
    tabbable={tabbable}
    today={today}
    minDate={minDate}
    maxDate={maxDate}
    weekStartsOn={weekStartsOn}
    reduced={reduced}
    formatters={formatters}
    idBase={uid}
    onPick={pick}
    instant={keyed}
    onHover={(date) => {
      setKeyed(false);
      if (anchor) setHover(date);
    }}
    onKey={onDayKey}
    onFocusDay={(date) => setFocusKey(keyOf(date))}
  />)}
                  </Months>
                </AnimatePresence>
              </div>
            </div>
          </div>

          <div className={styles.footer}>
            <div className={styles.summary}>
              <motion.span
    layoutId={layoutId}
    layout={layoutId ? "position" : void 0}
    className={styles.summaryValue}
    transition={GROW}
  >
                <Rolling text={shownText} direction={shownDirection} reduced={reduced} />
              </motion.span>
              <span className={styles.summaryCount}>
                {countText && <Rolling text={anchor && sameDay(anchor, hover) ? "Pick an end date" : countText} direction={shownDirection} reduced={reduced} />}
              </span>
            </div>
            <div className={styles.actions}>
              <button type="button" className={styles.ghost} onClick={() => close(true)}>Cancel</button>
              <button type="button" className={styles.primary} onClick={apply} disabled={!shown}>Apply</button>
            </div>
          </div>
          <p className={styles.srOnly} aria-live="polite">{status}</p>
        </SpringDropdown>}
      </AnimatePresence>
    </motion.div>
  </motion.div>;
}
export default DateRangePicker;
