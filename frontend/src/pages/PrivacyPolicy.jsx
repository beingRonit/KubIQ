import usePageMeta from "../app/usePageMeta.js";
import { Link } from "react-router-dom";

export default function PrivacyPolicy() {
  usePageMeta(
    "Privacy Policy | KubIQ",
    "How KubIQ handles your profile data, sessions, imports, and optional Gmail connection. Draft for product owner review."
  );

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <header>
        <p className="eyebrow">Legal</p>
        <h1 className="page-title mt-1">Privacy Policy</h1>
        <p className="page-subtitle">
          Last updated draft: December 2026. This page describes the data
          handling that is visible in the KubIQ product today.
        </p>
      </header>

      <div className="card border-warning bg-warning-soft p-4 text-sm text-ink" role="note">
        <strong>Draft for owner review.</strong> Sections marked
        &ldquo;To be confirmed&rdquo; describe details that have not been
        verified against the live system or company policy yet. This page is not
        legally approved and must be reviewed before launch.
      </div>

      <section className="card space-y-3 p-5 text-sm leading-6 text-ink sm:p-6">
        <h2 className="text-base font-semibold">What KubIQ collects</h2>
        <ul className="list-disc space-y-2 pl-5 text-muted">
          <li>
            <strong className="text-ink">Profile and transaction data.</strong>{" "}
            When you sign in, KubIQ loads your profile and its saved
            transactions for display and analysis.
          </li>
          <li>
            <strong className="text-ink">Local session.</strong> Your sign-in
            token is exchanged for a time-limited session token. That session
            is held in this browser tab using session storage, expires
            automatically, and is cleared when you sign out. The original
            bearer token is not stored in the browser.
          </li>
          <li>
            <strong className="text-ink">Sample imports.</strong> You can
            import sample or synthetic records into your profile. In local
            preview mode, no live data is loaded and the data is clearly
            labelled as synthetic.
          </li>
          <li>
            <strong className="text-ink">Optional Gmail connection.</strong>{" "}
            If an operator enables Gmail ingestion, KubIQ requests the
            read-only <span className="mono">gmail.readonly</span> scope.
            Only messages matching the approved sender allowlist and labels
            are processed, OTP and security mail is skipped, and raw email
            bodies are never stored. You can disconnect at any time, which
            revokes Google access and deletes the stored tokens.
          </li>
          <li>
            <strong className="text-ink">Chat questions.</strong> Financial
            Chat answers are produced by read-only queries against your own
            profile data. No external large language model is used, and chat
            messages are kept only in this browser tab for the current session.
          </li>
          <li>
            <strong className="text-ink">Analytics preferences.</strong> Your
            light or dark theme choice and sidebar state are stored locally in
            this browser so the interface looks the same when you return.
          </li>
        </ul>
      </section>

      <section className="card space-y-3 p-5 text-sm leading-6 text-ink sm:p-6">
        <h2 className="text-base font-semibold">Deleting your data</h2>
        <p className="text-muted">
          The Import Data page lets you permanently delete your profile data.
          This removes the profile together with its related emails, ingestion
          runs, transactions, dedup groups, recurring series, anomalies,
          forecasts, and insights, and signs you out. This action cannot be
          undone.
        </p>
      </section>

      <section className="card space-y-3 p-5 text-sm leading-6 text-ink sm:p-6">
        <h2 className="text-base font-semibold">To be confirmed by the product owner</h2>
        <ul className="list-disc space-y-2 pl-5 text-muted">
          <li>How long data is retained on the server and the deletion schedule for backups.</li>
          <li>Encryption details for data at rest and in transit beyond the token handling described above.</li>
          <li>Whether any third-party processors are used beyond Google for the optional Gmail connection, and under which agreements.</li>
          <li>The contact address for privacy requests and the process for exercising data rights in your region.</li>
          <li>The legal entity responsible for the service and the governing jurisdiction.</li>
        </ul>
      </section>

      <p className="text-sm text-muted">
        See also the <Link to="/terms" className="font-medium text-brand hover:underline">Terms and Conditions</Link>.
      </p>
    </div>
  );
}
