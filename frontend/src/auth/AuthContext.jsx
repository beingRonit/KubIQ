import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApiClient } from "../api/client.js";
import { DEMO_MODE } from "../config/demoMode.js";

const AuthContext = createContext(null);
const TOKEN_KEY = "kubiq.local.session.v1";
const EXPIRY_KEY = "kubiq.local.session.expiry.v1";
const PROFILE_KEY = "kubiq.local.profile.v1";

const DEMO_PROFILE = {
  id: -1,
  name: "Demo Profile",
  source_type: "SYNTHETIC",
};

const previewClient = new Proxy({ baseUrl: "" }, {
  get(target, property) {
    if (property in target) return target[property];
    return () => Promise.reject(
      new Error("This action is unavailable in local demo preview mode.")
    );
  },
});
// Largest delay a browser timer accepts reliably (~24.8 days).
const MAX_TIMEOUT_MS = 2 ** 31 - 1;

function storedValue(key) {
  try { return globalThis.sessionStorage?.getItem(key) ?? null; }
  catch { return null; }
}

function persist(key, value) {
  try {
    if (value === null) globalThis.sessionStorage?.removeItem(key);
    else globalThis.sessionStorage?.setItem(key, String(value));
  } catch { /* In-memory session remains usable when browser storage is unavailable. */ }
}

function validateProfiles(payload) {
  if (!payload || !Array.isArray(payload.items) || payload.items.some((item) =>
    !Number.isInteger(item.id) || typeof item.name !== "string" || typeof item.source_type !== "string")) {
    throw new ApiError("The profile response does not match the KubIQ API contract.", { code: "INVALID_RESPONSE" });
  }
  return payload.items;
}

function validateSession(payload) {
  const expiresAt = payload?.expires_at;
  if (!payload || typeof payload.session_token !== "string" || !payload.session_token
    || typeof expiresAt !== "string" || !Number.isFinite(Date.parse(expiresAt))) {
    throw new ApiError("The KubIQ API returned an invalid session response.", { code: "INVALID_RESPONSE" });
  }
  return payload;
}

// GET /api/v1/auth/session returns the principal, not a new token.
function validateSessionInfo(payload) {
  const valid = payload && typeof payload === "object"
    && payload.session === true
    && typeof payload.is_admin === "boolean"
    && (payload.profile_id === null || Number.isInteger(payload.profile_id))
    && (payload.is_admin || Number.isInteger(payload.profile_id))
    && typeof payload.expires_at === "string"
    && Number.isFinite(Date.parse(payload.expires_at));
  if (!valid) {
    throw new ApiError("The KubIQ API returned an invalid session response.", { code: "INVALID_RESPONSE" });
  }
  return payload;
}

function isExpired(expiresAt) {
  return typeof expiresAt === "string" && !(Date.parse(expiresAt) > Date.now());
}

export function AuthProvider({ children }) {
  const initialToken = storedValue(TOKEN_KEY);
  const initialExpiry = storedValue(EXPIRY_KEY);
  const stale = Boolean(initialToken) && isExpired(initialExpiry);
  const [session, setSession] = useState({
    token: DEMO_MODE ? null : (stale ? null : initialToken),
    expiresAt: DEMO_MODE ? null : (stale ? null : initialExpiry),
    profiles: DEMO_MODE ? [DEMO_PROFILE] : [],
    profile: DEMO_MODE ? DEMO_PROFILE : null,
    status: DEMO_MODE ? "ready" : (initialToken && !stale ? "checking" : "signed-out"),
    error: null,
    introPending: false,
    generation: 0,
  });
  // Non-secret counter that identifies the authenticated session. Consumers
  // such as the chat provider key their state on it, so a new login starts
  // clean without exposing or storing the token.
  const generationRef = useRef(0);
  const tokenRef = useRef(session.token);
  const timeoutRef = useRef(null);
  useEffect(() => { tokenRef.current = session.token; }, [session.token]);

  const clearTimer = useCallback(() => {
    if (timeoutRef.current !== null) {
      globalThis.clearTimeout(timeoutRef.current);
      timeoutRef.current = null;
    }
  }, []);

  const logout = useCallback(() => {
    if (DEMO_MODE) return;
    const token = tokenRef.current;
    clearTimer();
    tokenRef.current = null;
    persist(TOKEN_KEY, null);
    persist(EXPIRY_KEY, null);
    persist(PROFILE_KEY, null);
    setSession({ token: null, expiresAt: null, profiles: [], profile: null, status: "signed-out", error: null, introPending: false, generation: generationRef.current });
    // Best-effort server-side revocation; the local session is already gone.
    if (token) createApiClient({ token }).logout().catch(() => {});
  }, [clearTimer]);

  const scheduleExpiry = useCallback((expiresAt) => {
    clearTimer();
    const delay = Date.parse(expiresAt) - Date.now();
    if (!Number.isFinite(delay)) return;
    timeoutRef.current = globalThis.setTimeout(logout, Math.min(Math.max(delay, 0), MAX_TIMEOUT_MS));
  }, [clearTimer, logout]);

  useEffect(() => () => clearTimer(), [clearTimer]);

  const client = useMemo(
    () => DEMO_MODE ? previewClient : createApiClient({ token: session.token, onUnauthorized: logout }),
    [session.token, logout]
  );

  const signIn = useCallback(async (rawToken) => {
    if (DEMO_MODE) throw new ApiError("Sign-in is disabled in local demo preview mode.", { code: "DEMO_MODE" });
    const cleanToken = (rawToken || "").trim();
    if (!cleanToken) throw new ApiError("Enter the local bearer token configured for your KubIQ profile.", { code: "TOKEN_REQUIRED" });
    const issued = validateSession(await createApiClient().login(cleanToken));
    const authenticated = createApiClient({ token: issued.session_token });
    const profiles = validateProfiles(await authenticated.getProfiles());
    if (profiles.length === 0) {
      await authenticated.logout().catch(() => {});
      throw new ApiError("This token does not have access to a KubIQ profile.", { status: 403, code: "NO_PROFILE" });
    }
    const previousId = Number(storedValue(PROFILE_KEY));
    const previous = profiles.find((profile) => profile.id === previousId);
    const profile = previous || (profiles.length === 1 ? profiles[0] : null);
    persist(TOKEN_KEY, issued.session_token);
    persist(EXPIRY_KEY, issued.expires_at);
    if (!profile) persist(PROFILE_KEY, null);
    tokenRef.current = issued.session_token;
    scheduleExpiry(issued.expires_at);
    generationRef.current += 1;
    setSession({ token: issued.session_token, expiresAt: issued.expires_at, profiles, profile, status: profile ? "ready" : "choose-profile", error: null, introPending: true, generation: generationRef.current });
    return profiles;
  }, [scheduleExpiry]);

  useEffect(() => {
    if (DEMO_MODE || !session.token || session.status !== "checking") return;
    if (isExpired(session.expiresAt)) { logout(); return; }
    let active = true;
    const authenticated = createApiClient({ token: session.token });
    // A stored expiry is not proof the server session still exists, so validate it first.
    authenticated.getSession()
      .then(validateSessionInfo)
      .then((info) => {
        if (!active) return null;
        if (info.expires_at !== session.expiresAt) persist(EXPIRY_KEY, info.expires_at);
        return authenticated.getProfiles();
      })
      .then((payload) => {
        if (!active || payload === null) return;
        const profiles = validateProfiles(payload);
        if (!profiles.length) throw new ApiError("No profile is available for this session.", { status: 403, code: "NO_PROFILE" });
        const savedId = Number(storedValue(PROFILE_KEY));
        const profile = profiles.find((item) => item.id === savedId) || (profiles.length === 1 ? profiles[0] : null);
        if (profile) persist(PROFILE_KEY, profile.id);
        setSession((current) => ({ ...current, profiles, profile, status: profile ? "ready" : "choose-profile", error: null, introPending: current.introPending }));
      }).catch((error) => {
        if (!active) return;
        if (error.status === 401) logout();
        else setSession((current) => ({ ...current, status: "session-error", error: error.message || "Could not validate this session." }));
      });
    return () => { active = false; };
  }, [session.token, session.status, session.expiresAt, logout]);

  const retrySession = useCallback(() => {
    setSession((current) => current.token
      ? { ...current, status: "checking", error: null }
      : current);
  }, []);

  const completeIntro = useCallback(() => {
    setSession((current) => (current.introPending ? { ...current, introPending: false } : current));
  }, []);

  const selectProfile = useCallback((profileId) => {
    const profile = session.profiles.find((item) => item.id === Number(profileId));
    if (!profile) return;
    persist(PROFILE_KEY, profile.id);
    setSession((current) => ({ ...current, profile, status: "ready", error: null, introPending: true }));
  }, [session.profiles]);

  const value = useMemo(() => ({ ...session, client, signIn, selectProfile, retrySession, completeIntro, logout }),
    [session, client, signIn, selectProfile, retrySession, completeIntro, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used within AuthProvider");
  return value;
}

