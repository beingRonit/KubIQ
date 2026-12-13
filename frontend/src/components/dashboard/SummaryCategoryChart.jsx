import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const money = (paise) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(paise / 100);

const tooltipStyle = {
  contentStyle: {
    background: "var(--bg-elevated)",
    border: "1px solid var(--border)",
    borderRadius: 12,
    boxShadow: "var(--shadow-card)",
    color: "var(--text-primary)",
    fontSize: 12,
  },
  labelStyle: { color: "var(--text-secondary)", fontSize: 12 },
  itemStyle: { color: "var(--text-primary)" },
};

export default function SummaryCategoryChart({ rows, month }) {
  return (
    <section className="card p-5 sm:p-6" aria-labelledby="summary-chart-title">
      <div className="mb-5 flex items-start justify-between gap-3">
        <div>
          <h2 id="summary-chart-title" className="text-base font-semibold text-ink">Expense by category</h2>
          <p className="mt-1 text-xs text-muted">Category summary for {month}</p>
        </div>
      </div>
      {rows.length ? (
        <div className="h-[280px] w-full" role="img" aria-label={`Category expense totals for ${month}`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 4 }}>
              <CartesianGrid stroke="var(--border)" vertical={false} />
              <XAxis dataKey="category" tick={{ fontSize: 11, fill: "var(--text-muted)" }} axisLine={{ stroke: "var(--border)" }} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: "var(--text-muted)" }} axisLine={false} tickLine={false} tickFormatter={(value) => `${Math.round(value / 100000)}k`} />
              <Tooltip formatter={(value) => money(value)} {...tooltipStyle} />
              <Bar dataKey="expensePaise" name="Expenses" fill="var(--chart-expenses)" radius={[5, 5, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <p className="rounded-xl bg-subtle p-5 text-sm text-muted">No categorized expenses are available for this month.</p>
      )}
    </section>
  );
}
