import { useCallback, useEffect, useState } from "react";
import { sileo } from "sileo";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import { DEMO_MODE } from "../config/demoMode.js";
import usePageMeta from "../app/usePageMeta.js";

const SAMPLE_TRANSACTIONS = [
  {
    source_message_id: "sample-ui-salary-1",
    direction: "CREDIT",
    amount_paise: 7500000,
    currency: "INR",
    txn_date: "2025-03-01",
    merchant_raw: "Synthetic Payroll",
    merchant_norm: "SYNTHETIC PAYROLL",
    reference_id: "sal-2025-03",
    category: "Other",
    txn_type: "SALARY",
  },
  {
    source_message_id: "sample-ui-groceries-1",
    direction: "DEBIT",
    amount_paise: 245000,
    currency: "INR",
    txn_date: "2025-03-04",
    merchant_raw: "Fresh Basket",
    merchant_norm: "FRESH BASKET",
    reference_id: "groc-2025-03",
    category: "Groceries",
    txn_type: "PURCHASE",
  },
  {
    source_message_id: "sample-ui-sub-1",
    direction: "DEBIT",
    amount_paise: 49900,
    currency: "INR",
    txn_date: "2025-03-08",
    merchant_raw: "Cloud Stream",
    merchant_norm: "CLOUD STREAM",
    reference_id: "sub-2025-03",
    category: "Subscriptions",
    txn_type: "SUBSCRIPTION",
  },
];

const SAMPLE_EMAILS = [
  {
    message_id: "sample-ui-email-1",
    sender_domain: "alerts.synthetic.test",
    received_at: "2025-03-10T09:30:00+05:30",
    subject: "Payment alert",
    body_text: "INR 350.00 debited at Sample Cafe on 2025-03-10 Ref: UIEMAIL001",
  },
];

export default function ImportData() {
  return DEMO_MODE ? <DemoImportData /> : <ApiImportData />;
}

function DemoImportData() {
  const { transactions } = useFinanceData();

  usePageMeta(
    "Import Data | KubIQ",
    "Local preview import status for your KubIQ profile; live imports and Gmail connection are disabled."
  );

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow-demo">Demo mode · synthetic data</p>
        <h1 className="page-title mt-1">Import Data</h1>
        <p className="page-subtitle">
          Local preview uses synthetic transactions. Live imports and Gmail connection are off.
        </p>
      </header>

      <section className="card p-5">
        <h2 className="text-base font-semibold text-ink">Preview data</h2>
        <p className="mt-2 text-sm text-muted">
          {transactions.length} synthetic transactions loaded locally.
        </p>
        <p className="mt-3 text-sm text-muted">
          Sample imports, ingestion history, Gmail OAuth/sync, and profile deletion are disabled in preview mode.
        </p>
      </section>
    </div>
  );
}

function ApiImportData() {
  const { client, profile, transactions, importSample, importSampleEmails, deleteProfileData, refresh } = useFinanceData();
  const [busy, setBusy] = useState(false);
  const [importResult, setImportResult] = useState(null);
  const [importError, setImportError] = useState("");
  const [runs, setRuns] = useState([]);
  const [retryingRunId, setRetryingRunId] = useState(null);
  const [confirmChecked, setConfirmChecked] = useState(false);
  const [confirmText, setConfirmText] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [gmailStatus, setGmailStatus] = useState(null);
  const [gmailBusy, setGmailBusy] = useState(false);
  const [gmailError, setGmailError] = useState("");
  const [gmailResult, setGmailResult] = useState(null);
  const [gmailConfirm, setGmailConfirm] = useState(false);
  const [oauthPending, setOauthPending] = useState(false);

  usePageMeta(
    "Import Data | KubIQ",
    "Load sample records, review ingestion runs, manage read-only Gmail ingestion, and manage privacy data for your KubIQ profile."
  );

  const loadRuns = useCallback(async () => {
    try {
      const payload = await client.listIngestionRuns(profile.id);
      setRuns(payload?.items ?? []);
    } catch {
      /* Run history is auxiliary; import errors are surfaced directly. */
    }
  }, [client, profile.id]);

  const loadGmailStatus = useCallback(async () => {
    try {
      setGmailStatus(await client.getGmailStatus(profile.id));
    } catch {
      setGmailStatus(null);
    }
  }, [client, profile.id]);

  useEffect(() => {
    loadRuns();
    loadGmailStatus();
  }, [loadRuns, loadGmailStatus]);

  useEffect(() => {
    function handleOAuthMessage(event) {
      let apiOrigin = "";
      try { apiOrigin = new URL(client.baseUrl).origin; } catch { /* ignore malformed base URL */ }
      if (apiOrigin && event.origin !== apiOrigin) return;
      if (event?.data?.type !== "kubiq-gmail") return;
      setOauthPending(false);
      if (event.data.status === "error") {
        setGmailError("Gmail authorization was not completed. Try connecting again.");
      }
      loadGmailStatus();
    }
    window.addEventListener("message", handleOAuthMessage);
    return () => window.removeEventListener("message", handleOAuthMessage);
  }, [client.baseUrl, loadGmailStatus]);

  useEffect(() => {
    if (!oauthPending) return undefined;
    const timer = setInterval(async () => {
      try {
        const status = await client.getGmailStatus(profile.id);
        setGmailStatus(status);
        if (status.connected) setOauthPending(false);
      } catch {
        /* Keep polling while the consent window is open. */
      }
    }, 2000);
    const stop = setTimeout(() => setOauthPending(false), 120000);
    return () => { clearInterval(timer); clearTimeout(stop); };
  }, [oauthPending, client, profile.id]);

  async function handleSampleTransactions() {
    if (busy) return;
    setBusy(true);
    setImportError("");
    try {
      const result = await importSample(SAMPLE_TRANSACTIONS);
      setImportResult(result);
      sileo.success({
        title: "Sample import finished",
        description: `${result.transactions_created ?? 0} transactions created (run #${result.run_id ?? "?"}).`,
      });
      await loadRuns();
    } catch (error) {
      setImportError(error.message || "Sample transaction import failed.");
      sileo.error({ title: "Import failed", description: error.message || "Sample transaction import failed." });
    } finally {
      setBusy(false);
    }
  }

  async function handleSampleEmails() {
    if (busy) return;
    setBusy(true);
    setImportError("");
    try {
      const result = await importSampleEmails(SAMPLE_EMAILS);
      setImportResult(result);
      sileo.success({
        title: "Sample email processed",
        description: `${result.transactions_created ?? 0} transactions created (run #${result.run_id ?? "?"}).`,
      });
      await loadRuns();
    } catch (error) {
      setImportError(error.message || "Sample email import failed.");
      sileo.error({ title: "Import failed", description: error.message || "Sample email import failed." });
    } finally {
      setBusy(false);
    }
  }

  async function handleRetryRun(run) {
    if (retryingRunId !== null) return;
    setRetryingRunId(run.id);
    setImportError("");
    try {
      const isGmail = run.source_type === "gmail";
      const updated = await client.retryIngestionRun(profile.id, run.id, {
        emails: !isGmail && run.emails_needs_replay > 0 ? SAMPLE_EMAILS : [],
      });
      setImportResult({ ...updated, run_id: updated.id });
      sileo.success({ title: `Run #${run.id} retried`, description: `Status: ${updated.status ?? "updated"}.` });
      await refresh();
      await loadRuns();
      await loadGmailStatus();
    } catch (error) {
      setImportError(error.message || "Retry request failed.");
      sileo.error({ title: "Retry failed", description: error.message || "Retry request failed." });
    } finally {
      setRetryingRunId(null);
    }
  }

  async function handleStartGmail() {
    if (gmailBusy) return;
    setGmailBusy(true);
    setGmailError("");
    setGmailResult(null);
    const popup = window.open("about:blank", "kubiq-gmail-oauth", "width=540,height=700");
    try {
      const start = await client.startGmailAuth(profile.id);
      if (popup) {
        popup.location.href = start.authorization_url;
        setOauthPending(true);
      } else {
        window.location.assign(start.authorization_url);
      }
    } catch (error) {
      popup?.close();
      setGmailError(error.message || "Could not start Gmail authorization.");
      sileo.error({ title: "Gmail authorization", description: error.message || "Could not start Gmail authorization." });
    } finally {
      setGmailBusy(false);
    }
  }

  async function handleGmailSync() {
    if (gmailBusy) return;
    setGmailBusy(true);
    setGmailError("");
    setGmailResult(null);
    try {
      const result = await client.syncGmail(profile.id);
      setGmailResult(result);
      sileo.success({
        title: "Gmail sync finished",
        description: `${result.transactions_created ?? 0} transactions created (run #${result.run_id ?? result.id ?? "?"}).`,
      });
      await refresh();
      await loadRuns();
      await loadGmailStatus();
    } catch (error) {
      setGmailError(error.message || "Gmail sync failed.");
      sileo.error({ title: "Gmail sync failed", description: error.message || "Gmail sync failed." });
    } finally {
      setGmailBusy(false);
    }
  }

  async function handleGmailDisconnect() {
    if (gmailBusy || !gmailConfirm) return;
    setGmailBusy(true);
    setGmailError("");
    setGmailResult(null);
    try {
      await client.disconnectGmail(profile.id);
      setGmailConfirm(false);
      sileo.success({ title: "Gmail disconnected", description: "Google access was revoked and stored tokens were deleted." });
      await loadGmailStatus();
    } catch (error) {
      setGmailError(error.message || "Gmail disconnect failed.");
      sileo.error({ title: "Disconnect failed", description: error.message || "Gmail disconnect failed." });
    } finally {
      setGmailBusy(false);
    }
  }

  const gmailBadge = !gmailStatus || !gmailStatus.enabled
    ? "501 DISABLED"
    : !gmailStatus.configured
      ? "503 NOT CONFIGURED"
      : gmailStatus.connected
        ? "CONNECTED"
        : "READY TO CONNECT";
  const gmailBadgeClass = gmailStatus?.connected
    ? "chip chip-positive"
    : gmailStatus?.enabled && gmailStatus?.configured
      ? "chip chip-warning"
      : "chip chip-neutral";

  const canDelete = confirmChecked && confirmText.trim() === profile.name && !deleting;

  async function handleDeleteProfileData(event) {
    event.preventDefault();
    if (!canDelete) return;
    setDeleting(true);
    setDeleteError("");
    try {
      await deleteProfileData();
      sileo.success({ title: "Profile data deleted", description: "All imported data for this profile was removed." });
    } catch (error) {
      setDeleteError(error.message || "Profile deletion failed.");
      sileo.error({ title: "Deletion failed", description: error.message || "Profile deletion failed." });
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow">Sample import &amp; privacy</p>
        <h1 className="page-title mt-1">Import Data</h1>
        <p className="page-subtitle">
          Load synthetic/sample records into profile <strong className="text-ink">{profile.name}</strong> ({profile.source_type}).
        </p>
      </header>

      <section className="card p-5">
        <h2 className="text-base font-semibold text-ink">Synthetic &amp; sample import</h2>
        <p className="mt-1 text-sm text-muted">
          {(transactions ?? []).length} transactions are currently loaded in this profile. Re-importing the same sample records changes nothing.
        </p>
        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={busy}
            onClick={handleSampleTransactions}
            className="btn btn-primary"
          >
            {busy ? "Importing…" : "Import sample transactions"}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleSampleEmails}
            className="btn btn-secondary"
          >
            {busy ? "Processing…" : "Import sample email"}
          </button>
        </div>

        {importError && (
          <p role="alert" className="mt-4 rounded-xl border border-negative bg-negative-soft p-3 text-sm text-negative">
            {importError}
          </p>
        )}

        {importResult && (
          <div role="status" className="mt-4 rounded-xl border border-positive bg-positive-soft p-4 text-sm">
            <p className="font-semibold text-positive">Import status: {importResult.status} (Run #{importResult.run_id})</p>
            <p className="mt-1 text-xs text-muted">
              Seen: {importResult.emails_seen} · Created: {importResult.transactions_created}
              {importResult.duplicates_skipped !== undefined && ` · Duplicates skipped: ${importResult.duplicates_skipped}`}
              {importResult.needs_review !== undefined && ` · Needs review: ${importResult.needs_review}`}
              {importResult.failed !== undefined && ` · Failed: ${importResult.failed}`}
              {importResult.retryable !== undefined && ` · Retryable: ${importResult.retryable}`}
              {importResult.needs_source_replay !== undefined && ` · Needs replay: ${importResult.needs_source_replay}`}
              {importResult.analytics_status !== undefined && ` · Analytics: ${importResult.analytics_status}`}
            </p>
          </div>
        )}
      </section>

      {runs.length > 0 && (
        <section className="card p-5">
          <h2 className="text-base font-semibold text-ink">Ingestion runs</h2>
          <p className="mt-1 text-xs text-muted">Durable run history for this profile. No raw email bodies are stored.</p>
          <div className="table-shell mt-3">
            <table className="data-table min-w-[760px] text-xs">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Status</th>
                  <th>Analytics</th>
                  <th>Seen</th>
                  <th>Created</th>
                  <th>Skipped</th>
                  <th>Retryable</th>
                  <th>Needs replay</th>
                  <th>Failed</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => {
                  const canRetry = run.emails_retryable > 0 || run.analytics_status === "PENDING" || run.analytics_status === "FAILED";
                  return (
                    <tr key={run.id} className="transition-colors hover:bg-subtle">
                      <td className="font-medium">#{run.id}</td>
                      <td className="font-semibold">{run.status}</td>
                      <td>{run.analytics_status}</td>
                      <td className="tabular-nums">{run.emails_seen}</td>
                      <td className="tabular-nums">{run.transactions_created}</td>
                      <td className="tabular-nums">{run.emails_skipped_duplicate}</td>
                      <td className="tabular-nums">{run.emails_retryable}</td>
                      <td className="tabular-nums">{run.emails_needs_replay}</td>
                      <td className="tabular-nums">{run.emails_failed}</td>
                      <td>
                        {canRetry ? (
                          <button
                            type="button"
                            disabled={retryingRunId === run.id}
                            onClick={() => handleRetryRun(run)}
                            className="btn btn-secondary px-2.5 py-1 text-xs"
                          >
                            {retryingRunId === run.id ? "Retrying…" : "Retry"}
                          </button>
                        ) : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="card p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-ink">Gmail ingestion (read-only)</h2>
          <span className={gmailBadgeClass}>{gmailBadge}</span>
        </div>

        {(!gmailStatus || !gmailStatus.enabled) && (
          <>
            <p className="mt-2 text-sm text-muted">
              Gmail OAuth is disabled by default. Enable it only after the restricted-scope launch checklist is complete. .mbox upload remains disabled.
            </p>
            <p className="mt-2 text-xs text-muted">
              Required environment: <code className="text-xs">KUBIQ_GMAIL_ENABLED</code>, <code className="text-xs">GOOGLE_CLIENT_ID</code>, <code className="text-xs">GOOGLE_CLIENT_SECRET</code>, <code className="text-xs">GOOGLE_REDIRECT_URI</code>, <code className="text-xs">KUBIQ_TOKEN_ENCRYPTION_KEY</code>, plus an approved sender allowlist or Gmail label.
            </p>
          </>
        )}

        {gmailStatus?.enabled && !gmailStatus.configured && (
          <p className="mt-2 text-sm text-muted">
            Gmail is enabled but not fully configured, so every OAuth/sync request fails closed. Missing:{" "}
            <code className="text-xs">{(gmailStatus.missing ?? []).join(", ")}</code>.
          </p>
        )}

        {gmailStatus?.enabled && gmailStatus.configured && (
          <>
            <p className="mt-2 text-sm text-muted">
              Read-only scope <code className="text-xs">gmail.readonly</code>. Only messages matching the approved sender
              allowlist and labels are processed; OTP/security mail is skipped; raw email bodies are never persisted.
            </p>

            {!gmailStatus.connected && (
              <div className="mt-4">
                <button
                  type="button"
                  disabled={gmailBusy || oauthPending}
                  onClick={handleStartGmail}
                  className="btn btn-primary"
                >
                  {oauthPending ? "Waiting for Google consent…" : "Connect Gmail"}
                </button>
              </div>
            )}

            {gmailStatus.connected && (
              <div className="mt-3 space-y-3">
                <div className="rounded-xl border border-positive bg-positive-soft p-3 text-sm">
                  <p className="font-semibold text-positive">Connected: {gmailStatus.account_email || "Google account"}</p>
                  <p className="mt-1 text-xs text-muted">
                    Last sync: {gmailStatus.last_sync_at || "never"} · Status: {gmailStatus.last_sync_status || "not run"} ·
                    Cursor: {gmailStatus.has_history_cursor ? "incremental" : "initial pending"}
                    {gmailStatus.last_sync_error_code ? ` · Note: ${gmailStatus.last_sync_error_code}` : ""}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    disabled={gmailBusy}
                    onClick={handleGmailSync}
                    className="btn btn-primary"
                  >
                    {gmailBusy ? "Working…" : "Sync approved Gmail messages"}
                  </button>
                  <label className="flex items-center gap-2 text-xs text-muted">
                    <input type="checkbox" checked={gmailConfirm} onChange={(e) => setGmailConfirm(e.target.checked)} />
                    Disconnecting revokes Google access and deletes stored tokens.
                  </label>
                  <button
                    type="button"
                    disabled={gmailBusy || !gmailConfirm}
                    onClick={handleGmailDisconnect}
                    className="btn btn-danger disabled:opacity-40"
                  >
                    Disconnect Gmail
                  </button>
                </div>
              </div>
            )}

            {gmailError && (
              <p role="alert" className="mt-3 rounded-xl border border-negative bg-negative-soft p-3 text-sm text-negative">
                {gmailError}
              </p>
            )}

            {gmailResult && (
              <div role="status" className="mt-3 rounded-xl border border-positive bg-positive-soft p-3 text-sm">
                <p className="font-semibold text-positive">
                  Gmail sync {gmailResult.status} (Run #{gmailResult.run_id ?? gmailResult.id}, {gmailResult.mode})
                </p>
                <p className="mt-1 text-xs text-muted">
                  Seen: {gmailResult.emails_seen} · Created: {gmailResult.transactions_created} ·
                  Filtered: {gmailResult.emails_skipped_filter} · Security skipped: {gmailResult.emails_skipped_otp} ·
                  Duplicates: {gmailResult.emails_skipped_duplicate} · Rejected: {gmailResult.emails_rejected} ·
                  Retryable: {gmailResult.emails_retryable}
                  {gmailResult.last_error_code ? ` · Note: ${gmailResult.last_error_code}` : ""}
                </p>
              </div>
            )}

            <p className="mt-3 text-xs text-muted">
              .mbox upload remains disabled. Deleting this profile cascades stored Gmail connection metadata and encrypted tokens.
            </p>
          </>
        )}
      </section>

      <section className="rounded-2xl border border-negative bg-surface p-5 shadow-card">
        <h2 className="text-base font-semibold text-negative">Data &amp; privacy — delete profile data</h2>
        <p className="mt-1 text-sm text-muted">
          Active profile: <strong className="text-ink">{profile.name}</strong> (ID #{profile.id}, {profile.source_type}).
          Deleting profile data calls <code className="text-xs">DELETE /api/v1/profiles/{profile.id}/data</code> and permanently removes this profile and all cascade-related emails, ingestion runs, transactions, dedup groups, recurring series, anomalies, forecasts, and insights, then signs you out.
        </p>
        <form className="mt-4 space-y-3" onSubmit={handleDeleteProfileData}>
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={confirmChecked} onChange={(e) => setConfirmChecked(e.target.checked)} />
            I understand this permanently deletes all imported data for profile &ldquo;{profile.name}&rdquo;.
          </label>
          <label className="block text-xs font-medium text-muted">
            Type profile name (<strong className="text-ink">{profile.name}</strong>) to confirm
            <input
              type="text"
              className="field mt-1 block max-w-sm"
              value={confirmText}
              onChange={(e) => setConfirmText(e.target.value)}
              placeholder={profile.name}
            />
          </label>
          {deleteError && <p role="alert" className="text-sm text-negative">{deleteError}</p>}
          <button
            type="submit"
            disabled={!canDelete}
            className="btn btn-danger disabled:opacity-40"
          >
            {deleting ? "Deleting…" : "Delete all profile data"}
          </button>
        </form>
      </section>
    </div>
  );
}
