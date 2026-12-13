import { useState } from "react";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import Select from "../components/ui/Select.jsx";
import usePageMeta from "../app/usePageMeta.js";

const money = (paise) => new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2,
}).format(paise / 100);

const PERIODS_PER_MONTH = { WEEKLY: 52 / 12, MONTHLY: 1, QUARTERLY: 1 / 3, ANNUAL: 1 / 12 };

export default function Recurring() {
  const { recurring, loading } = useFinanceData();
  const [period, setPeriod] = useState("");
  const rows = recurring.filter((item) => !period || item.periodType === period);
  const activeCount = rows.filter((item) => item.status === "ACTIVE").length;
  const monthlyCommitmentPaise = Math.round(rows.reduce(
    (sum, item) => sum + (item.typicalAmountPaise ?? 0) * (PERIODS_PER_MONTH[item.periodType] ?? 0),
    0
  ));
  const nextCharge = rows
    .map((item) => item.nextExpected)
    .filter(Boolean)
    .sort((a, b) => a.localeCompare(b))[0] || "—";

  usePageMeta(
    "Recurring | KubIQ",
    "Review payments that appear regularly in your transaction history and keep track of their expected schedules."
  );

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow">Regular payments</p>
        <h1 className="page-title mt-1">Recurring</h1>
        <p className="page-subtitle">
          Review payments that appear regularly in your transaction history and keep track of their
          expected schedules.
        </p>
      </header>

      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2 text-xs font-medium text-muted">
          <span>Period</span>
          <Select
            aria-label="Filter by period"
            value={period}
            onChange={setPeriod}
            options={[
              { value: "", label: "All periods" },
              ...["WEEKLY", "MONTHLY", "QUARTERLY", "ANNUAL"].map((value) => ({
                value,
                label: value,
              })),
            ]}
          />
        </div>
      </div>

      {rows.length > 0 && (
        <section aria-label="Recurring insights" className="flex flex-wrap gap-3 text-xs text-muted">
          <span className="chip chip-neutral">
            Active series: <strong className="text-ink">{activeCount}</strong>
          </span>
          <span className="chip chip-neutral">
            Monthly commitment: <strong className="text-ink">{money(monthlyCommitmentPaise)}</strong>
          </span>
          <span className="chip chip-positive">
            Next charge: <strong>{nextCharge}</strong>
          </span>
        </section>
      )}

      {loading && !recurring.length ? (
        <p role="status" className="empty-state">Loading recurring series…</p>
      ) : rows.length === 0 ? (
        <p className="empty-state">No recurring series detected for the current profile and date range.</p>
      ) : (
        <div className="table-shell">
          <table className="data-table min-w-[820px]">
            <thead>
              <tr>
                <th>Merchant</th>
                <th>Period</th>
                <th>Typical amount</th>
                <th>Last amount</th>
                <th>Occurrences</th>
                <th>First seen</th>
                <th>Last seen</th>
                <th>Next expected</th>
                <th>Status</th>
                <th>Confidence</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => (
                <tr key={item.id} className="transition-colors hover:bg-subtle">
                  <td className="font-medium text-ink">{item.merchant}</td>
                  <td className="text-xs font-semibold text-muted">{item.periodType}</td>
                  <td className="tabular-nums">{money(item.typicalAmountPaise)}</td>
                  <td className="tabular-nums">{item.lastAmountPaise != null ? money(item.lastAmountPaise) : "—"}</td>
                  <td className="tabular-nums">{item.occurrences}</td>
                  <td className="tabular-nums">{item.firstSeen}</td>
                  <td className="tabular-nums">{item.lastSeen}</td>
                  <td className="tabular-nums">{item.nextExpected || "—"}</td>
                  <td>
                    <span className={item.status === "ACTIVE" ? "chip chip-positive" : "chip chip-warning"}>
                      {item.status}
                    </span>
                  </td>
                  <td className="text-xs text-muted">{item.confidence != null ? item.confidence.toFixed(2) : "Not available"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
