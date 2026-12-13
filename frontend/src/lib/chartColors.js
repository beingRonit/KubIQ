/**
 * Shared chart and category colors. Category colors are stable identities
 * reused across Dashboard, Categories, Transactions, Insights, and legends.
 * Meaning-based colors (income, expenses, ...) follow the KubIQ theme tokens
 * for light and dark mode.
 */
export const CATEGORY_COLORS = Object.freeze({
  Groceries: "#37836C",
  Food: "#D66770",
  Travel: "#4C8DAB",
  Shopping: "#5B45C8",
  Utilities: "#D4B46F",
  Subscriptions: "#B0709B",
  EMI_Loan: "#A58035",
  Health: "#43A5B5",
  Other: "#858596",
  Transfer: "#656574",
});

const CATEGORY_FALLBACK = "#858596";

export function categoryColor(category) {
  return CATEGORY_COLORS[category] ?? CATEGORY_FALLBACK;
}

export const CATEGORY_COLOR_LIST = Object.freeze(Object.values(CATEGORY_COLORS));

const MEANING_COLORS = Object.freeze({
  income: { light: "#37836C", dark: "#83C6A9" },
  expenses: { light: "#D66770", dark: "#E28A91" },
  savings: { light: "#5B45C8", dark: "#B7A6F6" },
  investments: { light: "#4C8DAB", dark: "#82BBD5" },
  goals: { light: "#D4B46F", dark: "#DCC58B" },
  neutral: { light: "#858596", dark: "#929292" },
});

export function chartColor(meaning, theme) {
  const entry = MEANING_COLORS[meaning] ?? MEANING_COLORS.neutral;
  return theme === "dark" ? entry.dark : entry.light;
}
