import { lazy, Suspense } from "react";
import { Route, Routes, Link, useLocation, useOutlet } from "react-router-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import MainLayout from "../components/layout/MainLayout.jsx";
import { EASE_OUT } from "../lib/motion.js";
import usePageMeta from "./usePageMeta.js";

const Dashboard = lazy(() => import("../pages/Dashboard.jsx"));
const Transactions = lazy(() => import("../pages/Transactions.jsx"));
const Categories = lazy(() => import("../pages/Categories.jsx"));
const Recurring = lazy(() => import("../pages/Recurring.jsx"));
const Anomalies = lazy(() => import("../pages/Anomalies.jsx"));
const Insights = lazy(() => import("../pages/Insights.jsx"));
const Forecast = lazy(() => import("../pages/Forecast.jsx"));
const ModelEvaluation = lazy(() => import("../pages/ModelEvaluation.jsx"));
const ImportData = lazy(() => import("../pages/ImportData.jsx"));
const Chat = lazy(() => import("../pages/Chat.jsx"));
const Settings = lazy(() => import("../pages/Settings.jsx"));
const PrivacyPolicy = lazy(() => import("../pages/PrivacyPolicy.jsx"));
const Terms = lazy(() => import("../pages/Terms.jsx"));

function NotFound() {
  usePageMeta(
    "Page not found | KubIQ",
    "The requested KubIQ page does not exist. Return to the dashboard to continue reviewing your finances."
  );
  return (
    <section className="card mx-auto max-w-xl p-8 text-center sm:p-10">
      <p className="eyebrow">Error 404</p>
      <h1 className="page-title mt-2">Page not found</h1>
      <p className="page-subtitle mx-auto">
        The page you are looking for does not exist in KubIQ. It may have been
        moved, or the address may be incorrect.
      </p>
      <Link to="/" className="btn btn-primary mt-6">
        Return to Dashboard
      </Link>
    </section>
  );
}

function LayoutRoute() {
  const location = useLocation();
  const outlet = useOutlet();
  const reduced = useReducedMotion();
  return (
    <MainLayout>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={location.pathname}
          initial={reduced ? { opacity: 0 } : { opacity: 0, y: 8 }}
          animate={reduced ? { opacity: 1 } : { opacity: 1, y: 0 }}
          exit={reduced ? { opacity: 0 } : { opacity: 0, y: -4 }}
          transition={reduced ? { duration: 0.12 } : { duration: 0.2, ease: EASE_OUT }}
        >
          <Suspense
            fallback={
              <p
                className="card p-5 text-sm text-muted"
                role="status"
                aria-live="polite"
              >
                Loading page…
              </p>
            }
          >
            {outlet}
          </Suspense>
        </motion.div>
      </AnimatePresence>
    </MainLayout>
  );
}

export default function AppRoutes() {
  return (
    <Routes>
      <Route element={<LayoutRoute />}>
        <Route index element={<Dashboard />} />
        <Route path="transactions" element={<Transactions />} />
        <Route path="categories" element={<Categories />} />
        <Route path="recurring" element={<Recurring />} />
        <Route path="anomalies" element={<Anomalies />} />
        <Route path="insights" element={<Insights />} />
        <Route path="forecast" element={<Forecast />} />
        <Route path="model-evaluation" element={<ModelEvaluation />} />
        <Route path="import-data" element={<ImportData />} />
        <Route path="chat" element={<Chat />} />
        <Route path="settings" element={<Settings />} />
        <Route path="privacy-policy" element={<PrivacyPolicy />} />
        <Route path="terms" element={<Terms />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
