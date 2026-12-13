import SwitchButton from "../components/kokonutui/switch-button.jsx";
import { useTheme } from "../state/ThemeContext.jsx";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import { DEMO_MODE } from "../config/demoMode.js";
import usePageMeta from "../app/usePageMeta.js";

function initials(name) {
  if (!name) return "?";
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();
}

export default function Settings() {
  const { theme, setTheme } = useTheme();
  const { profile } = useFinanceData();
  usePageMeta(
    "Settings | KubIQ",
    "Manage your KubIQ appearance preferences and review the current data mode."
  );

  const profileType = DEMO_MODE ? "Local Preview Profile" : profile?.source_type ?? "—";

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow">Preferences</p>
        <h1 className="page-title mt-1">Settings</h1>
        <p className="page-subtitle">
          Control how KubIQ looks on this device. Your choice is saved in this browser.
        </p>
      </header>

      <section className="card p-5 sm:p-6" aria-labelledby="profile-title">
        <h2 id="profile-title" className="text-base font-semibold text-ink">
          Profile
        </h2>
        <p className="mt-1 text-sm text-muted">
          The profile active for this session.
        </p>
        <div className="mt-4 flex items-center gap-4">
          <span
            className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-subtle text-lg font-bold text-ink"
            aria-hidden="true"
          >
            {initials(profile?.name)}
          </span>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-ink">{profile?.name ?? "—"}</p>
            <p className="mt-0.5 text-xs text-muted">{profileType}</p>
          </div>
        </div>
      </section>

      <section className="card p-5 sm:p-6" aria-labelledby="appearance-title">
        <h2 id="appearance-title" className="text-base font-semibold text-ink">
          Appearance
        </h2>
        <p className="mt-1 text-sm text-muted">
          Choose your preferred color theme.
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <SwitchButton
            theme={theme}
            onThemeChange={setTheme}
            showLabel
            reveal
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
          />
          <p className="text-xs text-muted" aria-live="polite">
            {theme === "dark" ? "Dark theme active" : "Light theme active"}
          </p>
        </div>
      </section>

      <section className="card p-5 sm:p-6" aria-labelledby="data-mode-title">
        <h2 id="data-mode-title" className="text-base font-semibold text-ink">
          Data mode
        </h2>
        <p className="mt-1 text-sm text-muted">
          {DEMO_MODE
            ? "This session runs in local preview mode with clearly labelled synthetic data. No live data is loaded."
            : "This session uses live data for the signed-in profile."}
        </p>
        <p className="mt-3">
          <span className={DEMO_MODE ? "chip chip-warning" : "chip chip-positive"}>
            {DEMO_MODE ? "PREVIEW · SYNTHETIC DATA" : "LIVE BACKEND DATA"}
          </span>
        </p>
      </section>
    </div>
  );
}
