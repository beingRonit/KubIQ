export const pageRoutes = Object.freeze([
  { label: "Dashboard", path: "/" },
  { label: "Transactions", path: "/transactions" },
  { label: "Categories", path: "/categories" },
  { label: "Recurring", path: "/recurring" },
  { label: "Anomalies", path: "/anomalies" },
  { label: "Insights", path: "/insights" },
  { label: "Forecast", path: "/forecast" },
  { label: "Model Evaluation", path: "/model-evaluation" },
  { label: "Import Data", path: "/import-data" },
  { label: "Chat", path: "/chat" },
  { label: "Settings", path: "/settings" },
  { label: "Privacy Policy", path: "/privacy-policy" },
  { label: "Terms and Conditions", path: "/terms" },
]);

export function routeForPath(pathname) {
  return pageRoutes.find((route) => route.path === pathname)?.label ?? null;
}
