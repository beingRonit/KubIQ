import { useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import { SPRING_SOFT } from "../lib/motion.js";
import Select from "../components/ui/Select.jsx";
import usePageMeta from "../app/usePageMeta.js";

const inr = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const TYPE_LABELS = {
  NEW_MERCHANT: "New merchant",
  BILL_INCREASE: "Bill increase",
  AMOUNT_SPIKE: "Amount spike",
};

// Tone distinguishes anomaly types from each other. The backend sends no
// severity, so these colours must not be read as a risk level.
const TYPE_TONES = {
  AMOUNT_SPIKE: { chip: "chip chip-warning", bar: "bg-warning" },
  BILL_INCREASE: { chip: "chip chip-warning", bar: "bg-warning" },
  NEW_MERCHANT: { chip: "chip chip-accent", bar: "bg-brand" },
};

const DEFAULT_TONE = { chip: "chip chip-neutral", bar: "bg-faint" };

function typeLabel(type) {
  if (TYPE_LABELS[type]) return TYPE_LABELS[type];
  const words = String(type ?? "Anomaly").replace(/_/g, " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function scoreText(score) {
  return score != null ? Number(score).toFixed(2) : "Not provided";
}

function Metric({ label, value, note }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-4 py-3">
      <p className="text-xs font-medium text-muted">{label}</p>
      <p className="mt-1 text-xl font-semibold tabular-nums text-ink">{value}</p>
      {note && <p className="mt-0.5 text-[11px] text-faint">{note}</p>}
    </div>
  );
}

export default function Anomalies() {
  const { anomalies, loading } = useFinanceData();
  const [kind, setKind] = useState("");
  const [expandedId, setExpandedId] = useState(null);
  const reduced = useReducedMotion();
  const triggerRefs = useRef(new Map());

  usePageMeta(
    "Anomalies | KubIQ",
    "Review unusual transactions and spending activity detected in your financial records."
  );

  const types = [...new Set(anomalies.map((item) => item.type))];
  const filtered = anomalies.filter((item) => !kind || item.type === kind);

  function toggle(id) {
    setExpandedId((current) => (current === id ? null : id));
  }

  function collapseAndFocus(id) {
    setExpandedId(null);
    triggerRefs.current.get(id)?.focus();
  }

  function handleCardKeyDown(event, id) {
    if (event.key === "Escape" && expandedId === id) {
      event.preventDefault();
      collapseAndFocus(id);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow">Unusual activity</p>
        <h1 className="page-title mt-1">Transaction Anomalies</h1>
        <p className="page-subtitle">
          Review unusual transactions and spending activity detected in your financial records.
        </p>
      </header>

      {!loading || anomalies.length > 0 ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Metric label="Flagged transactions" value={anomalies.length} />
          <Metric label="Anomaly types" value={types.length} note={types.map(typeLabel).join(", ")} />
          <Metric
            label="Showing"
            value={filtered.length}
            note={kind ? `Filtered to ${typeLabel(kind)}` : "All types"}
          />
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3 border-y border-line py-3">
        <p className="text-[11px] text-faint">Scores are detector output, not severity levels.</p>
        <div className="flex items-center gap-2 text-xs font-medium text-muted">
          <span id="anomaly-type-label">Anomaly type</span>
          <Select
            aria-labelledby="anomaly-type-label"
            value={kind}
            onChange={setKind}
            options={[
              { value: "", label: "All types" },
              ...types.map((type) => ({ value: type, label: type })),
            ]}
          />
        </div>
      </div>

      {loading && !anomalies.length ? (
        <p role="status" className="empty-state">Loading anomalies…</p>
      ) : filtered.length === 0 ? (
        <p className="empty-state">No anomalies flagged for the active profile and date range.</p>
      ) : (
        <div className="space-y-2.5">
          {filtered.map((item) => {
            const expanded = expandedId === item.id;
            const tone = TYPE_TONES[item.type] ?? DEFAULT_TONE;
            const txn = item.transaction;
            const credit = txn?.direction === "CREDIT";
            return (
              <article
                key={item.id}
                className="card overflow-hidden p-0"
                onKeyDown={(event) => handleCardKeyDown(event, item.id)}
              >
                <button
                  type="button"
                  ref={(node) => {
                    if (node) triggerRefs.current.set(item.id, node);
                    else triggerRefs.current.delete(item.id);
                  }}
                  onClick={() => toggle(item.id)}
                  aria-expanded={expanded}
                  aria-controls={`anomaly-details-${item.id}`}
                  className="flex w-full items-center gap-3 p-4 text-left transition-colors hover:bg-subtle sm:gap-4 sm:p-5"
                >
                  <span className={`h-10 w-1 shrink-0 rounded-full ${tone.bar}`} aria-hidden="true" />
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className={tone.chip}>{typeLabel(item.type)}</span>
                    </span>
                    <span className="mt-1.5 block break-words text-sm font-semibold text-ink">
                      {txn ? txn.merchant : `Transaction #${item.transactionId}`}
                    </span>
                    <span className="mt-0.5 block break-words text-xs text-muted">
                      {txn
                        ? `${txn.category} · ${txn.date}`
                        : "Transaction details unavailable for the active view"}
                    </span>
                  </span>
                  <span className="flex shrink-0 items-center gap-2.5 sm:gap-3.5">
                    {txn && (
                      <span
                        className={`text-right text-sm font-semibold tabular-nums ${
                          credit ? "text-positive" : "text-ink"
                        }`}
                      >
                        {`${credit ? "+" : "−"}${inr.format(txn.amountPaise / 100)}`}
                      </span>
                    )}
                    <svg
                      viewBox="0 0 24 24"
                      className={`h-4 w-4 shrink-0 text-muted transition-transform duration-200 ${expanded ? "rotate-180" : ""}`}
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <path d="m6 9 6 6 6-6" />
                    </svg>
                  </span>
                </button>

                <AnimatePresence initial={false}>
                  {expanded && (
                    <motion.section
                      id={`anomaly-details-${item.id}`}
                      key="details"
                      initial={{ height: 0, opacity: 0 }}
                      animate={{ height: "auto", opacity: 1 }}
                      exit={{ height: 0, opacity: 0 }}
                      transition={reduced ? { duration: 0 } : SPRING_SOFT}
                      style={{ overflow: "hidden" }}
                      className="border-t border-line bg-subtle"
                    >
                      <div className="space-y-3 p-4 text-sm sm:p-5">
                        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
                          <div>
                            <dt className="text-[11px] font-medium uppercase tracking-wide text-faint">
                              Transaction ID
                            </dt>
                            <dd className="mt-0.5 tabular-nums text-ink">#{item.transactionId}</dd>
                          </div>
                          <div>
                            <dt className="text-[11px] font-medium uppercase tracking-wide text-faint">
                              Anomaly type
                            </dt>
                            <dd className="mt-0.5 text-ink">{item.type}</dd>
                          </div>
                          <div>
                            <dt className="text-[11px] font-medium uppercase tracking-wide text-faint">
                              Detector
                            </dt>
                            <dd className="mt-0.5 text-ink">{item.method}</dd>
                          </div>
                          <div>
                            <dt className="text-[11px] font-medium uppercase tracking-wide text-faint">
                              Detector score
                            </dt>
                            <dd className="mt-0.5 tabular-nums text-ink">{scoreText(item.score)}</dd>
                          </div>
                          {txn && (
                            <div>
                              <dt className="text-[11px] font-medium uppercase tracking-wide text-faint">
                                Transaction
                              </dt>
                              <dd className="mt-0.5 text-ink">
                                {txn.merchant} · {txn.category} · {txn.date}
                              </dd>
                            </div>
                          )}
                        </dl>
                        <div>
                          <p className="text-[11px] font-medium uppercase tracking-wide text-faint">
                            Why it was flagged
                          </p>
                          <p className="mt-1 leading-6 text-muted">{item.reason}</p>
                        </div>
                      </div>
                    </motion.section>
                  )}
                </AnimatePresence>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
