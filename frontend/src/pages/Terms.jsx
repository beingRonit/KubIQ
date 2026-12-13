import usePageMeta from "../app/usePageMeta.js";
import { Link } from "react-router-dom";

export default function Terms() {
  usePageMeta(
    "Terms and Conditions | KubIQ",
    "The terms of use for the KubIQ personal finance dashboard. Draft for product owner review."
  );

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <header>
        <p className="eyebrow">Legal</p>
        <h1 className="page-title mt-1">Terms and Conditions</h1>
        <p className="page-subtitle">
          Last updated draft: December 2026. These terms describe how you may
          use the KubIQ dashboard.
        </p>
      </header>

      <div className="card border-warning bg-warning-soft p-4 text-sm text-ink" role="note">
        <strong>Draft for owner review.</strong> This page has not been
        legally approved. Complete and approve it before launch.
      </div>

      <section className="card space-y-3 p-5 text-sm leading-6 text-ink sm:p-6">
        <h2 className="text-base font-semibold">Using KubIQ</h2>
        <ul className="list-disc space-y-2 pl-5 text-muted">
          <li>
            KubIQ is a personal finance dashboard. You sign in with a bearer
            token issued by the operator of your KubIQ instance and are
            responsible for keeping that token confidential.
          </li>
          <li>
            Use the service only for your own profiles and only with data you
            are allowed to process.
          </li>
          <li>
            Do not attempt to disrupt the service, probe other profiles, or
            bypass access controls.
          </li>
        </ul>
      </section>

      <section className="card space-y-3 p-5 text-sm leading-6 text-ink sm:p-6">
        <h2 className="text-base font-semibold">Your data and your responsibility</h2>
        <ul className="list-disc space-y-2 pl-5 text-muted">
          <li>
            Forecasts, insights, and anomaly flags are estimates computed
            from your transaction history. They are not financial advice and
            should not be relied on as the sole basis for financial decisions.
          </li>
          <li>
            You can export your transactions as CSV and permanently delete
            your profile data from the Import Data page.
          </li>
          <li>
            Local preview mode uses clearly labelled synthetic data. Values
            shown in preview mode are not your real financial information.
          </li>
        </ul>
      </section>

      <section className="card space-y-3 p-5 text-sm leading-6 text-ink sm:p-6">
        <h2 className="text-base font-semibold">To be confirmed by the product owner</h2>
        <ul className="list-disc space-y-2 pl-5 text-muted">
          <li>The legal entity offering the service and the governing law.</li>
          <li>Availability commitments, maintenance windows, and any service-level terms.</li>
          <li>Limitation of liability and indemnification language.</li>
          <li>How changes to these terms will be communicated and when they take effect.</li>
          <li>A contact address for terms-related questions.</li>
        </ul>
      </section>

      <p className="text-sm text-muted">
        See also the <Link to="/privacy-policy" className="font-medium text-brand hover:underline">Privacy Policy</Link>.
      </p>
    </div>
  );
}
