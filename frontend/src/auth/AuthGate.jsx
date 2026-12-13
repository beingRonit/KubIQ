import { useState } from "react";
import { FinanceDataProvider, useFinanceData } from "../state/FinanceDataContext.jsx";
import { ChatSessionProvider } from "../state/ChatSessionContext.jsx";
import { useAuth } from "./AuthContext.jsx";
import AppRoutes from "../app/routes.jsx";
import usePageMeta from "../app/usePageMeta.js";
import InsightLens from "../components/InsightLens.jsx";

function Panel({ children }) {
  return (
    <main className="grid min-h-screen place-items-center bg-canvas p-5 text-ink">
      <section className="card w-full max-w-lg p-6 sm:p-8">{children}</section>
    </main>
  );
}

function SignIn() {
  const { signIn } = useAuth();
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  usePageMeta(
    "Sign in | KubIQ",
    "Sign in to your KubIQ profile using the local bearer token configured by the backend operator."
  );
  async function submit(event) {
    event.preventDefault();
    setBusy(true); setError("");
    try { await signIn(token); setToken(""); }
    catch (failure) { setError(failure.message || "Sign in failed."); }
    finally { setBusy(false); }
  }
  return <Panel>
    <p className="eyebrow">KubIQ · Local API</p>
    <h1 className="mt-2 text-2xl font-bold">Sign in to your profile</h1>
    <p className="mt-2 text-sm leading-6 text-muted">Use the local bearer token configured for your profile by the backend operator. KubIQ exchanges it for a time-limited session token and does not store the original token in the browser.</p>
    <form className="mt-6 space-y-4" onSubmit={submit}>
      <label className="block text-sm font-medium">Local bearer token
        <input className="field mt-2" type="password" autoComplete="current-password" value={token} onChange={(event) => setToken(event.target.value)} required />
      </label>
      {error && <p role="alert" className="text-sm text-negative">{error}</p>}
      <button className="btn btn-primary" disabled={busy}>{busy ? "Signing in…" : "Continue"}</button>
    </form>
    <p className="mt-5 text-xs text-muted">The session is held in this browser tab, expires automatically, and is cleared on sign out. Do not use this local prototype over an untrusted network.</p>
  </Panel>;
}

function ProfileChoice() {
  const { profiles, selectProfile, logout } = useAuth();
  usePageMeta(
    "Choose a profile | KubIQ",
    "Select the KubIQ profile whose saved transactions and insights you want to review."
  );
  return <Panel>
    <p className="eyebrow">Profile access</p>
    <h1 className="mt-2 text-2xl font-bold">Choose a profile</h1>
    <p className="mt-2 text-sm text-muted">Only profiles available to this sign-in are shown.</p>
    <ul className="mt-5 space-y-2">{profiles.map((profile) => <li key={profile.id}><button className="w-full rounded-xl border border-line bg-surface p-4 text-left hover:bg-subtle" onClick={() => selectProfile(profile.id)}><span className="font-semibold">{profile.name}</span><span className="ml-2 text-xs text-muted">{profile.source_type}</span></button></li>)}</ul>
    <button className="btn btn-secondary mt-5" onClick={logout}>Sign out</button>
  </Panel>;
}

function DataLoading() {
  usePageMeta(
    "Loading profile | KubIQ",
    "KubIQ is loading your profile transactions from the local API."
  );
  return <Panel><p role="status">Loading profile data from the KubIQ API…</p></Panel>;
}

function DataError({ error, refresh }) {
  usePageMeta(
    "Could not load profile | KubIQ",
    "KubIQ could not load profile data from the local API. Retry the request or return to sign in."
  );
  return <Panel><h1 className="text-xl font-bold">Could not load profile data</h1><p role="alert" className="mt-2 text-sm text-negative">{error}</p><button className="btn btn-primary mt-4" onClick={refresh}>Retry</button></Panel>;
}

function DataGate() {
  const { transactions, loading, error, refresh } = useFinanceData();
  const auth = useAuth();
  const dataReady = !loading && transactions !== null;
  const dataFailed = transactions === null && Boolean(error);
  if (auth.introPending) {
    return (
      <InsightLens
        ready={dataReady}
        failed={dataFailed}
        onComplete={auth.completeIntro}
      />
    );
  }
  if (transactions === null && loading) return <DataLoading />;
  if (transactions === null && error) return <DataError error={error} refresh={refresh} />;
  return <>
    {error && <div role="alert" className="fixed bottom-4 right-4 z-50 max-w-md rounded-xl border border-line bg-surface p-4 text-sm text-negative shadow-card">{error} <button className="ml-2 underline" onClick={refresh}>Retry</button></div>}
    <AppRoutes />
  </>;
}

function SessionChecking() {
  usePageMeta(
    "KubIQ",
    "KubIQ is restoring your local session."
  );
  return <Panel><p role="status">Restoring local session…</p></Panel>;
}

function SessionError({ error, onReturn, onRetry }) {
  usePageMeta(
    "Session expired | KubIQ",
    "Your KubIQ session could not be restored. Retry the check or return to sign in to continue."
  );
  return <Panel><h1 className="text-xl font-bold">Session could not be restored</h1><p role="alert" className="mt-2 text-sm text-negative">{error}</p><div className="mt-4 flex flex-wrap gap-3"><button className="btn btn-primary" onClick={onRetry}>Retry</button><button className="btn btn-secondary" onClick={onReturn}>Return to sign in</button></div></Panel>;
}

export default function AuthGate() {
  const auth = useAuth();
  if (auth.status === "checking") return <SessionChecking />;
  if (auth.status === "session-error") return <SessionError error={auth.error} onReturn={auth.logout} onRetry={auth.retrySession} />;
  if (auth.status === "signed-out") return <SignIn />;
  if (!auth.profile) return <ProfileChoice />;
  // Chat state sits above the profile-keyed data provider: a profile switch
  // must not clear the conversation, but a new authenticated session must.
  return (
    <ChatSessionProvider key={auth.generation}>
      <FinanceDataProvider key={auth.profile.id}>
        <DataGate />
      </FinanceDataProvider>
    </ChatSessionProvider>
  );
}
