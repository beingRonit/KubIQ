import DonutChart from "../components/arc/donut-chart/donut-chart.jsx";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import { categoryColor } from "../lib/chartColors.js";
import usePageMeta from "../app/usePageMeta.js";

const money = (paise) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(paise / 100);

export default function Categories() {
  const { summary } = useFinanceData();

  usePageMeta(
    "Categories | KubIQ",
    "Explore how your spending is distributed across categories for the selected period."
  );

  const rows = summary?.byCategory ?? [];
  const total = summary?.expensePaise ?? 0;
  const data = rows.map((row) => ({
    key: row.category,
    label: row.category,
    value: row.expensePaise / 100,
    paise: row.expensePaise,
    color: categoryColor(row.category),
    meta: true,
    percent: total ? (row.expensePaise / total) * 100 : 0,
  }));

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow">Spending breakdown</p>
        <h1 className="page-title mt-1">Categories</h1>
        <p className="page-subtitle">
          Explore how your spending is distributed across categories for the selected period.
        </p>
      </header>

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="card p-5 sm:p-6" aria-label="Category expense donut">
          <DonutChart
            data={data}
            label="Category expenses"
            totalLabel="Total"
            formatValue={(value) =>
              new Intl.NumberFormat("en-IN", {
                style: "currency",
                currency: "INR",
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              }).format(value)
            }
            legendAction="select"
            groupBelow={0}
            maxSegments={11}
            emptyLabel="No categorized expenses"
          />
        </section>

        <section className="card p-5 sm:p-6" aria-labelledby="breakdown-title">
          <h2 id="breakdown-title" className="mb-3 font-semibold text-ink">Spending by category</h2>
          {data.length ? (
            <ul>
              {data.map((item) => (
                <li
                  key={item.key}
                  className="flex items-center justify-between gap-3 border-t border-line py-4 first:border-t-0 first:pt-1"
                >
                  <span className="flex min-w-0 items-center gap-2 text-sm text-ink">
                    <span
                      className="inline-block h-3 w-3 shrink-0 rounded-full"
                      style={{ background: item.color }}
                      aria-hidden="true"
                    />
                    <span className="truncate">{item.label}</span>
                  </span>
                  <span className="shrink-0 text-sm tabular-nums text-muted">
                    {money(item.paise)} · {item.percent.toFixed(1)}%
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="empty-state">No categorized expenses are available for the summary month.</p>
          )}
        </section>
      </div>
    </div>
  );
}
