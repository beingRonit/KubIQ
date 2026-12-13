import { useState } from "react";
import { NavLink } from "react-router-dom";
import Logo from "../brand/Logo.jsx";

const NAV_ITEMS = [
  { label: "Dashboard", icon: "grid", route: "/" },
  { label: "Transactions", icon: "arrows", route: "/transactions" },
  { label: "Categories", icon: "pie", route: "/categories" },
  { label: "Recurring", icon: "repeat", route: "/recurring" },
  { label: "Anomalies", icon: "alert", route: "/anomalies" },
  { label: "Insights", icon: "spark", route: "/insights" },
  { label: "Forecast", icon: "chart", route: "/forecast" },
  { label: "Model Evaluation", icon: "layers", route: "/model-evaluation" },
  { label: "Import Data", icon: "upload", route: "/import-data" },
  { label: "Chat", icon: "message", route: "/chat" },
  { label: "Settings", icon: "settings", route: "/settings" },
];

function Icon({ name, className = "h-5 w-5" }) {
  const common = {
    className,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": true,
  };
  const paths = {
    grid: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.5" /></>,
    arrows: <><path d="M7 7h12l-3-3" /><path d="M17 17H5l3 3" /><path d="M19 7l-3 3M5 17l3-3" /></>,
    pie: <><path d="M12 3v9h9" /><path d="M20.5 15A9 9 0 1 1 9 3.5" /></>,
    repeat: <><path d="m17 2 4 4-4 4" /><path d="M3 11V9a3 3 0 0 1 3-3h15" /><path d="m7 22-4-4 4-4" /><path d="M21 13v2a3 3 0 0 1-3 3H3" /></>,
    alert: <><path d="M12 3 2.8 19a1.2 1.2 0 0 0 1 1.8h16.4a1.2 1.2 0 0 0 1-1.8L12 3Z" /><path d="M12 9v4m0 3h.01" /></>,
    spark: <><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z" /><path d="m19 16 .8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z" /></>,
    chart: <><path d="M4 19V5m0 14h17" /><path d="m7 15 4-4 3 2 6-7" /></>,
    layers: <><path d="m12 3 9 5-9 5-9-5 9-5Z" /><path d="m3 12 9 5 9-5M3 16l9 5 9-5" /></>,
    upload: <><path d="M12 16V4m-4 4 4-4 4 4" /><path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4" /></>,
    message: <><path d="M21 12a8 8 0 0 1-8 8H5.6L3 21.5V12a8 8 0 0 1 8-8h2a8 8 0 0 1 8 8Z" /><path d="M8.5 10.5h7M8.5 14h4.5" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z" /></>,
  };
  return <svg {...common}>{paths[name]}</svg>;
}

function CollapseIcon({ collapsed }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={`h-4 w-4 transition-transform duration-300 ease-[cubic-bezier(0.32,1.28,0.4,1)] ${
        collapsed ? "rotate-180" : ""
      }`}
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M14.5 6.5 9 12l5.5 5.5" />
    </svg>
  );
}

function NavList({ collapsed, onNavigate, isDrawer }) {
  return (
    <nav
      id={isDrawer ? "workspace-nav-drawer" : "workspace-nav"}
      aria-label="Workspace"
      className="flex flex-1 flex-col gap-1 overflow-y-auto py-1"
    >
      {NAV_ITEMS.map((item, index) => (
        <NavLink
          key={item.route}
          to={item.route}
          end={item.route === "/"}
          onClick={onNavigate}
          aria-label={item.label}
          title={collapsed ? item.label : undefined}
          className={({ isActive }) =>
            `relative flex min-h-[44px] items-center rounded-xl text-sm font-medium transition-colors duration-150 ${
              collapsed ? "justify-center px-0" : "gap-3 px-3"
            } ${
              isActive
                ? collapsed
                  ? "text-ink"
                  : "bg-subtle text-ink"
                : "text-muted hover:bg-subtle hover:text-ink"
            }`
          }
        >
          {({ isActive }) => (
            <>
              {isActive && !collapsed && (
                <span
                  className="absolute left-0 top-1/2 h-5 w-1 -translate-y-1/2 rounded-r-full bg-brand"
                  aria-hidden="true"
                />
              )}
              <span
                className={`grid shrink-0 place-items-center rounded-lg ${
                  collapsed ? "h-9 w-9" : ""
                } ${isActive && collapsed ? "bg-subtle" : ""}`}
              >
                <Icon name={item.icon} className="h-[18px] w-[18px] shrink-0" />
              </span>
              <span
                className={`whitespace-nowrap transition-all duration-300 ease-[cubic-bezier(0.32,1.1,0.4,1)] ${
                  collapsed
                    ? "w-0 shrink-0 overflow-hidden opacity-0"
                    : "min-w-0 flex-1 truncate opacity-100"
                }`}
                style={{
                  transitionDelay: collapsed ? "0ms" : `${70 + index * 40}ms`,
                }}
              >
                {item.label}
              </span>
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );
}

export default function Sidebar({
  mobileOpen,
  onClose,
  collapsed,
  onToggleCollapse,
}) {
  const [pointerInside, setPointerInside] = useState(false);
  const [focusInside, setFocusInside] = useState(false);
  const engaged = pointerInside || focusInside;
  const expanded = !collapsed || engaged;

  function handleToggleCollapse() {
    if (!collapsed) {
      setPointerInside(false);
      setFocusInside(false);
    }
    onToggleCollapse();
  }

  const collapseButton = (
    <button
      type="button"
      onClick={handleToggleCollapse}
      aria-expanded={!collapsed}
      aria-controls="workspace-sidebar"
      aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
      title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
      className={`grid shrink-0 place-items-center rounded-lg text-muted transition-colors duration-150 hover:bg-subtle hover:text-ink ${
        collapsed ? "h-8 w-8" : "h-10 w-10"
      }`}
    >
      <CollapseIcon collapsed={collapsed} />
    </button>
  );

  return (
    <>
      {mobileOpen && (
        <button
          type="button"
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
          onClick={onClose}
          aria-label="Close navigation"
        />
      )}

      {/* Desktop rail: icon-only at rest, expands to full labels on hover or focus. */}
      <aside
        id="workspace-sidebar"
        aria-label="Main navigation"
        className="fixed inset-y-0 left-0 z-40 hidden flex-col rounded-r-2xl border-r border-line bg-sidebar px-3 py-5 transition-[width] duration-[420ms] ease-[cubic-bezier(0.32,1.28,0.4,1)] md:flex"
        style={{ width: expanded ? 264 : 76 }}
        onPointerEnter={() => setPointerInside(true)}
        onPointerLeave={() => setPointerInside(false)}
        onFocus={() => setFocusInside(true)}
        onBlur={(event) => {
          if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) {
            setFocusInside(false);
          }
        }}
      >
        {expanded ? (
          <div className="flex min-h-[44px] items-center gap-3 px-3">
            <div className="flex min-w-0 flex-1 items-center">
              <Logo />
            </div>
            {collapseButton}
          </div>
        ) : (
          <div className="-mx-3 flex min-h-[44px] items-center justify-center px-2">
            <Logo collapsed />
          </div>
        )}
        <p
          className={`eyebrow px-3 pb-1 pt-2 transition-opacity duration-200 ${
            expanded ? "opacity-100" : "pointer-events-none opacity-0"
          }`}
          aria-hidden={expanded ? undefined : "true"}
        >
          Workspace
        </p>
        <NavList collapsed={!expanded} />
      </aside>

      {/* Mobile drawer: full labels, closes after navigation. */}
      <aside
        aria-label="Main navigation"
        aria-hidden={mobileOpen ? undefined : "true"}
        {...(mobileOpen ? {} : { inert: "" })}
        className={`fixed inset-y-0 left-0 z-40 flex w-[264px] max-w-[85vw] flex-col border-r border-line bg-sidebar px-4 py-5 transition-transform duration-[250ms] ease-[cubic-bezier(0.32,1.1,0.4,1)] md:hidden ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex min-h-[44px] items-center justify-between gap-2.5 px-3">
          <Logo onNavigate={onClose} className="min-w-0 flex-1" />
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-muted transition-colors hover:bg-subtle hover:text-ink"
          >
            <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden="true">
              <path d="M6 6l12 12M18 6 6 18" />
            </svg>
          </button>
        </div>
        <p className="eyebrow px-3 pb-1 pt-2">Workspace</p>
        <NavList isDrawer collapsed={false} onNavigate={onClose} />
      </aside>
    </>
  );
}
