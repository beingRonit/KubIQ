const money = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export default function RecentTransactions({ transactions }) {
  return (
    <section className="card p-5 sm:p-6" aria-labelledby="recent-title">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div>
          <h2 id="recent-title" className="text-base font-semibold text-ink">Latest transactions</h2>
          <p className="mt-1 text-xs text-muted">Most recent activity in your selected range</p>
        </div>
      </div>
      {transactions.length ? (
        <ul className="divide-y divide-line">
          {transactions.map((txn) => {
            const income = txn.direction === "CREDIT";
            return (
              <li key={txn.id} className="flex items-center justify-between gap-3 py-4 first:pt-2 last:pb-1">
                <div className="flex min-w-0 items-center gap-3">
                  <span
                    className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-sm font-bold ${income ? "bg-positive-soft text-positive" : "bg-subtle text-muted"}`}
                    aria-hidden="true"
                  >
                    {txn.merchant.slice(0, 1)}
                  </span>
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-ink">{txn.merchant}</p>
                    <p className="mt-0.5 text-xs text-muted">{txn.category} · {txn.date}</p>
                  </div>
                </div>
                <p className={`shrink-0 text-sm font-semibold tabular-nums ${income ? "text-positive" : "text-negative"}`}>
                  {income ? "+" : "−"}{money.format(Math.abs(txn.amountPaise) / 100)}
                </p>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="rounded-xl bg-subtle p-5 text-sm text-muted">No transactions in the selected range.</p>
      )}
    </section>
  );
}
