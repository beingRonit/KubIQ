import AnimatedNumber from "../ui/AnimatedNumber.jsx";

const icons = {
  income: <><path d="M4 16.5 9 11l3.5 3.5L20 7" /><path d="M14 7h6v6" /></>,
  expenses: <><path d="m4 7 5 5 3.5-3.5L20 16" /><path d="M14 16h6v-6" /></>,
  net: <><path d="M4 12h16" /><path d="m13 5 7 7-7 7" /><path d="m11 5-7 7 7 7" /></>,
  anomaly: <><path d="M12 3 2.8 19a1.2 1.2 0 0 0 1 1.8h16.4a1.2 1.2 0 0 0 1-1.8L12 3Z" /><path d="M12 9v4m0 3h.01" /></>,
};

export default function StatCard({ label, value, format, tone, icon }) {
  const color = tone === "positive" ? "text-positive" : tone === "negative" ? "text-negative" : "text-ink";
  const iconBg =
    tone === "positive"
      ? "bg-positive-soft text-positive"
      : tone === "negative"
        ? "bg-negative-soft text-negative"
        : "bg-subtle text-muted";
  return (
    <article className="card p-5 sm:p-6">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium text-muted">{label}</p>
          <p className={`mt-3 text-2xl font-bold tracking-tight sm:text-[28px] ${color}`}>
            {value == null || format == null ? "—" : <AnimatedNumber value={value} format={format} />}
          </p>
        </div>
        <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${iconBg}`}>
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {icons[icon]}
          </svg>
        </span>
      </div>
    </article>
  );
}
