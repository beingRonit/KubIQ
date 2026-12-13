import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import { DEMO_MODE } from "../config/demoMode.js";
import Select from "../components/ui/Select.jsx";
import usePageMeta from "../app/usePageMeta.js";

const money = (paise) => new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2,
}).format(paise / 100);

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

export default function Forecast() {
  return DEMO_MODE ? <DemoForecast /> : <ApiForecast />;
}

function DemoForecast() {
  usePageMeta(
    "Forecast | KubIQ",
    "Forecast generation status for the local KubIQ preview profile; no forecast values are fabricated."
  );
  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow-demo">Demo mode · not generated</p>
        <h1 className="page-title mt-1">Forecast</h1>
        <p className="page-subtitle">
          Forecast generation is unavailable in local preview. No model runs and no forecast values are fabricated.
        </p>
      </header>
      <section className="card p-6">
        <p className="text-sm font-semibold text-ink">Forecast unavailable</p>
        <p className="mt-2 text-sm text-muted">
          Turn off Preview Mode to load forecast estimates.
        </p>
      </section>
    </div>
  );
}

function ApiForecast() {
  const { forecasts, client, profile, dateRange, loading } = useFinanceData();
  const [horizon, setHorizon] = useState(3);
  const [items, setItems] = useState(forecasts);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  usePageMeta(
    "Forecast | KubIQ",
    "Model estimate of future monthly expense and net cash flow for your KubIQ profile, clearly separated from actual history."
  );

  useEffect(() => {
    setItems(forecasts);
  }, [forecasts]);

  async function handleHorizonChange(nextHorizon) {
    setHorizon(nextHorizon);
    setBusy(true);
    setError("");
    try {
      const payload = await client.getForecast(profile.id, { ...dateRange, horizon: nextHorizon });
      setItems((payload.items ?? []).map((row) => ({
        id: row.id,
        month: row.target_month,
        metric: row.metric,
        model: row.model,
        predictedPaise: row.predicted_paise,
      })));
    } catch (failure) {
      setError(failure.message || "Could not load forecast.");
    } finally {
      setBusy(false);
    }
  }

  const byMonth = new Map();
  for (const row of items) {
    const entry = byMonth.get(row.month) || { month: row.month, EXPENSE: 0, NET: 0, model: row.model };
    if (row.metric === "EXPENSE") entry.EXPENSE = row.predictedPaise;
    if (row.metric === "NET") entry.NET = row.predictedPaise;
    byMonth.set(row.month, entry);
  }
  const chartData = Array.from(byMonth.values()).sort((a, b) => a.month.localeCompare(b.month));
  const modelName = items[0]?.model || "recurring_aware";
  const nextMonth = chartData[0];
  const expenseMonths = chartData.filter((entry) => entry.EXPENSE > 0);
  const averageExpensePaise = expenseMonths.length
    ? Math.round(expenseMonths.reduce((sum, entry) => sum + entry.EXPENSE, 0) / expenseMonths.length)
    : 0;

  return (
    <div className="space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="eyebrow">Forecast · estimate</p>
          <h1 className="page-title mt-1">Forecast</h1>
          <p className="page-subtitle">
            Estimated spending based on your available transaction history. Forecasts are estimates,
            not financial advice.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs font-medium text-muted">
          <span>Horizon (months)</span>
          <Select
            aria-label="Forecast horizon"
            value={horizon}
            onChange={handleHorizonChange}
            options={[1, 3, 6, 12, 24].map((months) => ({
              value: months,
              label: `${months} months`,
            }))}
          />
        </div>
      </header>

      {error && (
        <p role="alert" className="rounded-xl border border-negative bg-negative-soft p-4 text-sm text-negative">
          {error}
        </p>
      )}

      {loading || busy ? (
        <p role="status" className="empty-state">Loading forecast…</p>
      ) : items.length === 0 ? (
        <p className="empty-state">No forecast available. Import transactions to generate an estimate.</p>
      ) : (
        <>
          <section aria-label="Forecast insights" className="flex flex-wrap gap-3 text-xs text-muted">
            <span className="chip chip-neutral">
              Next month expense estimate: <strong className="text-ink">{money(nextMonth?.EXPENSE ?? 0)}</strong>
            </span>
            <span className="chip chip-neutral">
              Next month net estimate: <strong className="text-ink">{money(nextMonth?.NET ?? 0)}</strong>
            </span>
            <span className="chip chip-neutral">
              Average monthly estimate: <strong className="text-ink">{money(averageExpensePaise)}</strong>
            </span>
          </section>
          <div className="card h-80 p-5">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: "var(--text-muted)" }} axisLine={{ stroke: "var(--border)" }} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: "var(--text-muted)" }} axisLine={false} tickLine={false} tickFormatter={(v) => `${Math.round(v / 100)}`} />
                <Tooltip formatter={(v) => money(v)} {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 12, color: "var(--text-secondary)" }} />
                <Bar dataKey="EXPENSE" name="Estimated expense" fill="var(--chart-expenses)" />
                <Bar dataKey="NET" name="Estimated net" fill="var(--chart-income)" />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="table-shell">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Target month</th>
                  <th>Metric</th>
                  <th>Model</th>
                  <th>Predicted amount (estimate)</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={`${item.month}-${item.metric}`} className="transition-colors hover:bg-subtle">
                    <td className="tabular-nums">{item.month}</td>
                    <td className="text-xs font-semibold text-muted">{item.metric}</td>
                    <td className="text-xs text-muted">{item.model}</td>
                    <td className="font-semibold tabular-nums">{money(item.predictedPaise)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
