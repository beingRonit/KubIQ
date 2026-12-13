import { useMemo } from "react";
import SummaryCategoryChart from "../components/dashboard/SummaryCategoryChart.jsx";
import RecentTransactions from "../components/dashboard/RecentTransactions.jsx";
import StatCard from "../components/dashboard/StatCard.jsx";
import SummaryMonthSelect from "../components/dashboard/SummaryMonthSelect.jsx";
import BarChart from "../components/arc/bar-chart/bar-chart.jsx";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import { formatMonthKey } from "../lib/month-format.js";
import usePageMeta from "../app/usePageMeta.js";

const money = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const monthTitle = new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric" });
const monthShort = new Intl.DateTimeFormat("en-IN", { month: "short" });

export default function Dashboard() {
  const {
    transactions, summary, dateRange,
    selectedMonth, availableMonths, setSelectedMonth,
  } = useFinanceData();

  usePageMeta(
    "Dashboard | KubIQ",
    "Your income, expenses, monthly spending and recent transaction activity for the selected profile."
  );

  const rows = transactions ?? [];
  const recent = [...rows]
    .sort((a, b) => b.date.localeCompare(a.date) || Number(b.id) - Number(a.id))
    .slice(0, 5);
  const formatPaise = (paise) => money.format(paise / 100);
  const summaryMonth = summary?.month ? formatMonthKey(summary.month) : "no month";

  /** Real monthly expense totals from the active (range-filtered) transactions. */
  const monthlyExpenses = useMemo(() => {
    const byMonth = new Map();
    for (const txn of rows) {
      if (txn.direction !== "DEBIT") continue;
      if (txn.countsInTotals === false) continue;
      const month = txn.date.slice(0, 7);
      byMonth.set(month, (byMonth.get(month) || 0) + txn.amountPaise);
    }
    const months = [...byMonth.keys()].sort();
    const multiYear = new Set(months.map((month) => month.slice(0, 4))).size > 1;
    return months.map((month) => {
      const [year, monthNum] = month.split("-").map(Number);
      const date = new Date(year, monthNum - 1, 1);
      return {
        key: month,
        label: monthTitle.format(date),
        axisLabel: monthShort.format(date) + (multiYear ? ` ${String(year).slice(2)}` : ""),
        // Integer paise; formatPaise converts once for display.
        value: byMonth.get(month),
      };
    });
  }, [rows]);

  const expensePeriod = monthlyExpenses.length
    ? `${monthlyExpenses[0].label} – ${monthlyExpenses[monthlyExpenses.length - 1].label}`
    : "";

  return (
    <div className="space-y-7 sm:space-y-8">
      <section className="flex flex-col justify-between gap-4 xl:flex-row xl:items-end">
        <div>
          <h1 className="page-title">Dashboard</h1>
          <p className="page-subtitle">
            Your income, expenses and recent activity, all in one place.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {availableMonths.length > 0 && (
            <SummaryMonthSelect
              value={selectedMonth}
              months={availableMonths}
              onChange={setSelectedMonth}
            />
          )}
        </div>
      </section>

      <section aria-label="Financial summary" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label={`Income · ${summaryMonth}`}
          value={summary ? summary.incomePaise : null}
          format={formatPaise}
          tone="positive"
          icon="income"
        />
        <StatCard
          label={`Expenses · ${summaryMonth}`}
          value={summary ? summary.expensePaise : null}
          format={formatPaise}
          tone="negative"
          icon="expenses"
        />
        <StatCard
          label={`Net cash flow · ${summaryMonth}`}
          value={summary ? summary.netPaise : null}
          format={formatPaise}
          tone={summary && summary.netPaise < 0 ? "negative" : "positive"}
          icon="net"
        />
        <StatCard
          label={`Transactions${dateRange.from || dateRange.to ? " in range" : " in profile"}`}
          value={rows.length}
          format={(value) => String(value)}
          tone="neutral"
          icon="anomaly"
        />
      </section>

      {summary && (
        <section aria-label="Summary metadata" className="flex flex-wrap gap-3 text-xs text-muted">
          <span className="chip chip-neutral">
            Unlinked refunds: <strong className="text-ink">{formatPaise(summary.refundsUnlinkedPaise ?? 0)}</strong>
          </span>
          <span className="chip chip-neutral">
            Excluded transfers: <strong className="text-ink">{summary.excluded?.transfers ?? 0}</strong>
          </span>
          <span className="chip chip-neutral">
            Excluded duplicates: <strong className="text-ink">{summary.excluded?.duplicates ?? 0}</strong>
          </span>
          {Number(summary.excluded?.pending_review ?? 0) > 0 && (
            <span className="chip chip-warning">
              Pending review: <strong>{summary.excluded.pending_review}</strong>
            </span>
          )}
        </section>
      )}

      <section className="card p-5 sm:p-6" aria-labelledby="monthly-expenses-title">
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <h2 id="monthly-expenses-title" className="text-base font-semibold text-ink">
              Monthly expenses
            </h2>
            <p className="mt-1 text-xs text-muted">
              Debit totals per month from the active transaction range
            </p>
          </div>
        </div>
        {monthlyExpenses.length ? (
          <BarChart
            data={monthlyExpenses}
            label="Monthly expenses"
            period={expensePeriod}
            categoryLabel="Month"
            averageLabel="Monthly average"
            valueLabel="Expenses"
            formatValue={formatPaise}
          />
        ) : (
          <p className="empty-state">
            No expense transactions are available for the active date range.
          </p>
        )}
      </section>

      <section className="grid gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(320px,1fr)]">
        <SummaryCategoryChart rows={summary?.byCategory ?? []} month={summary?.month ? formatMonthKey(summary.month) : "selected data"} />
        <RecentTransactions transactions={recent} />
      </section>
    </div>
  );
}
