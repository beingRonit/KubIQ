import { useLocation } from "react-router-dom";
import { useAuth } from "../../auth/AuthContext.jsx";
import { useFinanceData } from "../../state/FinanceDataContext.jsx";
import { DEMO_MODE } from "../../config/demoMode.js";
import DateRangePicker from "../arc/date-range-picker/date-range-picker.jsx";
import Select from "../ui/Select.jsx";

/** App state uses local YYYY-MM-DD strings; Arc uses {start,end} Dates. Convert
 * without toISOString so a date can never shift across a time-zone boundary. */
function parseLocalDate(key) {
  if (!key) return null;
  const [year, month, day] = key.split("-").map(Number);
  if (!year || !month || !day) return null;
  return new Date(year, month - 1, day);
}

function toLocalKey(date) {
  const year = String(date.getFullYear()).padStart(4, "0");
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function toArcRange(range) {
  const start = parseLocalDate(range.from) ?? (range.to ? parseLocalDate(range.to) : null);
  const end = parseLocalDate(range.to) ?? start;
  return start && end ? { start, end } : null;
}

export default function Header({ onMenuClick }) {
  const { profile, dateRange, setDateRange } = useFinanceData();
  const { logout, profiles, selectProfile } = useAuth();
  const { pathname } = useLocation();
  const onDashboard = pathname === "/";
  const hasRange = Boolean(dateRange.from || dateRange.to);

  function clearRange() {
    setDateRange({ from: "", to: "" });
  }

  function applyArcRange(next) {
    setDateRange({
      from: next ? toLocalKey(next.start) : "",
      to: next ? toLocalKey(next.end) : "",
    });
  }

  const arcRange = toArcRange(dateRange);

  return (
    <header className="sticky top-0 z-20 flex min-h-[68px] flex-wrap items-center justify-between gap-3 border-b border-line bg-canvas px-4 py-3 sm:px-7 lg:px-10 md:pl-[264px] lg:pl-[264px]">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onMenuClick}
          className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-line bg-surface text-ink md:hidden"
          aria-label="Open navigation"
        >
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <path d="M4 6h16M4 12h16M4 18h16" />
          </svg>
        </button>
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2.5">
        {onDashboard && (
          <div className="flex items-center gap-2">
            <DateRangePicker
              value={arcRange}
              onChange={applyArcRange}
              label="Analytics date range"
              locale="en-IN"
            />
            {hasRange && (
              <button type="button" className="btn btn-secondary" onClick={clearRange}>
                Clear
              </button>
            )}
          </div>
        )}
        {!onDashboard && hasRange && (
          <span className="chip chip-neutral max-w-full" title="Active analytics date range">
            <span className="hidden sm:inline">Range</span>
            <span className="mono truncate">
              {dateRange.from || "start"} to {dateRange.to || "end"}
            </span>
            <button
              type="button"
              onClick={clearRange}
              aria-label="Clear date range"
              title="Clear date range"
              className="ml-0.5 grid h-6 w-6 place-items-center rounded text-muted hover:text-ink"
            >
              <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true">
                <path d="M6 6l12 12M18 6 6 18" />
              </svg>
            </button>
          </span>
        )}
        {!DEMO_MODE && profiles.length > 1 && (
          <Select
            aria-label="Switch profile"
            value={profile.id}
            onChange={(next) => selectProfile(Number(next))}
            options={profiles.map((item) => ({ value: item.id, label: item.name }))}
            className="max-w-[15rem]"
          />
        )}
        <span className={DEMO_MODE ? "chip chip-warning" : "chip chip-positive"}>
          {DEMO_MODE ? "DEMO MODE · SYNTHETIC DATA" : `${profile.source_type} · API`}
        </span>
        {!DEMO_MODE && (
          <button type="button" className="btn btn-secondary" onClick={logout}>
            Sign out
          </button>
        )}
      </div>
    </header>
  );
}
