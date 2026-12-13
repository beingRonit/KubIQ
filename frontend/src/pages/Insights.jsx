import { useMemo, useState } from "react";
import { evidenceDetail } from "../api/mapping.js";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import usePageMeta from "../app/usePageMeta.js";

// Groups follow the backend `kind` values one-to-one. Nothing is reclassified:
// an insight that does not match a known kind falls into "Other insights".
const GROUPS = [
  {
    key: "FORGOTTEN_SUBSCRIPTION",
    title: "Subscriptions to review",
    chip: "chip chip-warning",
    bar: "bg-warning",
  },
  {
    key: "UNUSUAL_SPEND",
    title: "Spending patterns",
    chip: "chip chip-negative",
    bar: "bg-negative",
  },
  {
    key: "TOP_CATEGORY_SHIFT",
    title: "Category shifts",
    chip: "chip chip-accent",
    bar: "bg-brand",
  },
  {
    key: "BILL_INCREASE",
    title: "Bill changes",
    chip: "chip chip-warning",
    bar: "bg-warning",
  },
];

const KNOWN_KINDS = new Set(GROUPS.map((group) => group.key));

// A short human title per backend kind. The observation itself always stays the
// backend sentence, so no wording here replaces or rewords the finding.
const TITLES = {
  BILL_INCREASE: "Bill increase detected",
  UNUSUAL_SPEND: "Unusual transaction",
  TOP_CATEGORY_SHIFT: "Category spending shift",
  FORGOTTEN_SUBSCRIPTION: "Subscription still charging",
};

const OTHER_GROUP = {
  key: "OTHER",
  title: "Other insights",
  chip: "chip chip-neutral",
  bar: "bg-faint",
};

const SCOPES = [
  { key: "period", label: "Selected period" },
  { key: "history", label: "Full profile history" },
];

function humanize(kind) {
  if (TITLES[kind]) return TITLES[kind];
  const words = String(kind ?? "Insight").replace(/_/g, " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function groupOf(kind) {
  return GROUPS.find((group) => group.key === kind) ?? OTHER_GROUP;
}

function groupItems(items) {
  return GROUPS
    .map((group) => ({ ...group, items: items.filter((item) => item.kind === group.key) }))
    .filter((group) => group.items.length > 0)
    .concat(
      items.some((item) => !KNOWN_KINDS.has(item.kind))
        ? [{ ...OTHER_GROUP, items: items.filter((item) => !KNOWN_KINDS.has(item.kind)) }]
        : [],
    );
}

function EvidenceToggle({ ids = [], txnById, evidenceById = new Map() }) {
  const [open, setOpen] = useState(false);
  const count = ids.length;
  return (
    <div className="mt-2.5">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="inline-flex items-center gap-1.5 rounded-md text-xs font-medium text-muted transition-colors hover:text-ink"
      >
        <span>
          {count === 0 ? "No evidence transactions" : `${count} evidence transaction${count === 1 ? "" : "s"}`}
        </span>
        {count > 0 && (
          <svg
            viewBox="0 0 24 24"
            className={`h-3.5 w-3.5 transition-transform duration-200 ${open ? "rotate-180" : ""}`}
            fill="none"
            stroke="currentColor"
            strokeWidth="2.25"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="m6 9 6 6 6-6" />
          </svg>
        )}
      </button>
      {open && count > 0 && (
        <ul className="mt-2 space-y-1 rounded-lg bg-subtle px-3 py-2 text-xs text-muted">
          {ids.map((id) => {
            const key = String(id);
            // The full-history view can reference rows outside the date-filtered
            // transaction list, so it prefers the evidence rows sent with it.
            const record = txnById.get(key) ?? evidenceById.get(key);
            return (
              <li key={id} className="tabular-nums">
                #{id} · {evidenceDetail(record)}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function InsightCard({ item, tone, txnById, evidenceById }) {
  return (
    <article className="card flex gap-3.5 p-4 sm:p-5">
      <span className={`w-1 shrink-0 rounded-full ${tone.bar}`} aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <h3 className="text-sm font-semibold text-ink">{humanize(item.kind)}</h3>
        <p className="mt-1.5 max-w-[68ch] text-sm leading-6 text-ink">{item.text}</p>
        <EvidenceToggle
          ids={item.evidenceTransactionIds}
          txnById={txnById}
          evidenceById={evidenceById}
        />
      </div>
    </article>
  );
}

function InsightList({ items, txnById, evidenceById = new Map(), emptyLabel }) {
  if (items.length === 0) {
    return <p className="empty-state">{emptyLabel}</p>;
  }
  return (
    <div className="space-y-5">
      {groupItems(items).map((group) => (
        <section key={group.key} aria-labelledby={`group-${group.key}`} className="space-y-2">
          <div className="flex items-baseline justify-between gap-3">
            <h3 id={`group-${group.key}`} className="text-xs font-semibold uppercase tracking-wider text-muted">
              {group.title}
            </h3>
            <span className="text-xs tabular-nums text-faint">{group.items.length}</span>
          </div>
          {group.items.map((item, index) => (
            <InsightCard
              key={item.id ?? `${group.key}-${index}`}
              item={item}
              tone={group}
              txnById={txnById}
              evidenceById={evidenceById}
            />
          ))}
        </section>
      ))}
    </div>
  );
}

export default function Insights() {
  const {
    insights = [],
    independentInsights = [],
    independentInsightsSummary,
    independentInsightsEvidence = new Map(),
    independentInsightsLoading,
    independentInsightsError,
    transactions = [],
    dateRange = { from: "", to: "" },
    loading,
  } = useFinanceData();
  const [scope, setScope] = useState("period");

  const txnById = useMemo(
    () => new Map((transactions ?? []).map((txn) => [String(txn.id), txn])),
    [transactions],
  );
  const activeRange = dateRange.from || dateRange.to
    ? `${dateRange.from || "start"} to ${dateRange.to || "end"}`
    : "";

  usePageMeta(
    "Insights | KubIQ",
    "Explore spending patterns and useful observations from your transaction history, for the selected period or the full profile history.",
  );

  const summary = independentInsightsSummary;

  return (
    <div className="mx-auto w-full max-w-[1080px] space-y-6">
      <header>
        <h1 className="page-title">Financial Insights</h1>
        <p className="page-subtitle">
          Explore spending patterns and useful observations from your transaction history.
        </p>
      </header>

      <div
        role="group"
        aria-label="Insight scope"
        className="inline-flex rounded-xl border border-line bg-surface p-1"
      >
        {SCOPES.map((item) => {
          const active = scope === item.key;
          return (
            <button
              key={item.key}
              type="button"
              aria-pressed={active}
              onClick={() => setScope(item.key)}
              className={`rounded-lg px-3.5 py-1.5 text-sm font-medium transition-colors ${
                active ? "bg-brand text-brand-contrast" : "text-muted hover:bg-subtle hover:text-ink"
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </div>

      {scope === "period" ? (
        <section aria-labelledby="period-insights-title" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-line pb-3">
            <h2 id="period-insights-title" className="text-base font-semibold text-ink">
              Insights for selected period
            </h2>
            <div className="flex flex-wrap items-center gap-2">
              {activeRange && (
                <span className="chip chip-neutral">Range: {activeRange}</span>
              )}
              <span className="text-xs tabular-nums text-muted">
                {insights.length} insight{insights.length === 1 ? "" : "s"}
              </span>
            </div>
          </div>

          {loading && insights.length === 0 ? (
            <p role="status" className="empty-state">Loading insights…</p>
          ) : (
            <InsightList
              items={insights}
              txnById={txnById}
              emptyLabel="No insights are available for the selected period."
            />
          )}
        </section>
      ) : (
        <section aria-labelledby="history-insights-title" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-line pb-3">
            <div>
              <h2 id="history-insights-title" className="text-base font-semibold text-ink">
                Insights across full history
              </h2>
              <p className="mt-0.5 text-xs text-muted">
                Uses every saved transaction in this profile, so it can differ from the selected period.
              </p>
            </div>
            <span className="text-xs tabular-nums text-muted">
              {independentInsights.length} insight{independentInsights.length === 1 ? "" : "s"}
            </span>
          </div>

          {summary && !independentInsightsLoading && (
            <p className="text-xs text-muted">
              Analysed {summary.processed_transactions} transactions
              {" · "}
              {summary.recurring_series} recurring series
              {activeRange ? " · date filter not applied" : ""}
            </p>
          )}

          {independentInsightsLoading ? (
            <p role="status" className="empty-state">Analysing your full transaction history…</p>
          ) : independentInsightsError ? (
            <p role="alert" className="rounded-xl border border-warning/30 bg-warning-soft p-4 text-sm text-warning">
              Full-history insights are unavailable: {independentInsightsError}
            </p>
          ) : (
            <InsightList
              items={independentInsights}
              txnById={txnById}
              evidenceById={independentInsightsEvidence}
              emptyLabel="No additional patterns were found across this profile's history."
            />
          )}
        </section>
      )}
    </div>
  );
}
