/**
 * Canonical month-key helpers for the dashboard.
 *
 * App state stores months as `YYYY-MM` (the same key sent to the summary API
 * and derived from transaction dates). Display text must always be derived
 * from that single key so the shown year can never drift from the selected
 * value or be assembled from a range.
 */
const MONTH_KEY = /^(\d{4})-(\d{2})$/;
const MONTH_YEAR = new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric" });

export function parseMonthKey(key) {
  if (typeof key !== "string") return null;
  const match = MONTH_KEY.exec(key);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  if (month < 1 || month > 12) return null;
  return { year, month };
}

export function formatMonthKey(key, fallback = "") {
  const parsed = parseMonthKey(key);
  if (!parsed) return typeof key === "string" && key ? key : fallback;
  return MONTH_YEAR.format(new Date(parsed.year, parsed.month - 1, 1));
}
