const DEFAULT_API_URL = "http://127.0.0.1:8000";

export function configuredApiUrl() {
  const value = import.meta.env?.VITE_KUBIQ_API_URL;
  return (value || DEFAULT_API_URL).replace(/\/+$/, "");
}

export class ApiError extends Error {
  constructor(message, { status = 0, code = "NETWORK_ERROR" } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

function queryString(values = {}) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const result = params.toString();
  return result ? `?${result}` : "";
}

function errorMessage(payload, fallback) {
  if (payload && typeof payload.error === "object" && typeof payload.error?.message === "string") {
    return payload.error.message;
  }
  // FastAPI's native shape, including validation detail arrays.
  if (typeof payload?.detail === "string") return payload.detail;
  if (Array.isArray(payload?.detail) && typeof payload.detail[0]?.msg === "string") return payload.detail[0].msg;
  return fallback;
}

function errorCode(payload, fallback) {
  if (payload && typeof payload.error === "object" && typeof payload.error?.code === "string") {
    return payload.error.code;
  }
  return fallback;
}

export class ApiClient {
  constructor({ baseUrl = configuredApiUrl(), fetchImpl = globalThis.fetch, token = null, onUnauthorized = null } = {}) {
    if (typeof fetchImpl !== "function") throw new TypeError("Fetch is unavailable");
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    // Native fetch throws on an unbound receiver; injected test doubles are used as given.
    this.fetchImpl = fetchImpl === globalThis.fetch ? fetchImpl.bind(globalThis) : fetchImpl;
    this.token = token;
    this.onUnauthorized = onUnauthorized;
  }

  async request(path, { method = "GET", body, responseType = "json", authenticated = true, signal } = {}) {
    const headers = new Headers();
    if (authenticated && this.token) headers.set("Authorization", `Bearer ${this.token}`);
    if (body !== undefined) headers.set("Content-Type", "application/json");
    let response;
    try {
      response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method,
        headers,
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
        ...(signal ? { signal } : {}),
        credentials: "omit",
      });
    } catch (error) {
      if (error?.name === "AbortError") throw error;
      throw new ApiError("Cannot reach the KubIQ API. Check that the local backend is running.");
    }

    if (response.status === 401) {
      if (authenticated) this.onUnauthorized?.();
      let payload = {};
      try { payload = await response.json(); } catch { /* sanitized fallback below */ }
      throw new ApiError(errorMessage(payload, "Your session is invalid or expired. Sign in again."), {
        status: 401, code: errorCode(payload, "UNAUTHORIZED"),
      });
    }
    if (!response.ok) {
      let payload = {};
      try { payload = await response.json(); } catch { /* sanitized fallback below */ }
      throw new ApiError(errorMessage(payload, `KubIQ API request failed (${response.status}).`), {
        status: response.status, code: errorCode(payload, "HTTP_ERROR"),
      });
    }
    if (responseType === "blob") {
      const disposition = response.headers.get("content-disposition") || "";
      const filename = disposition.match(/filename\*?=(?:UTF-8''|\")?([^\";]+)/i)?.[1]?.replace(/\"/g, "") || "transactions.csv";
      return { blob: await response.blob(), filename };
    }
    if (response.status === 204) return null;
    try { return await response.json(); }
    catch { throw new ApiError("KubIQ API returned an invalid JSON response.", { status: response.status, code: "INVALID_RESPONSE" }); }
  }

  getProfiles(options = {}) { return this.request("/api/v1/profiles", options); }
  login(token) {
    return this.request("/api/v1/auth/login", { method: "POST", body: { token }, authenticated: false });
  }
  logout() { return this.request("/api/v1/auth/logout", { method: "POST" }); }
  getSession(options = {}) { return this.request("/api/v1/auth/session", options); }
  listTransactions(profileId, range = {}, options = {}) {
    return this.request(`/api/v1/transactions${queryString({ profile_id: profileId, from: range.from, to: range.to, category: range.category })}`, options);
  }
  getSummary(profileId, month, options = {}) {
    return this.request(`/api/v1/summary${queryString({ profile_id: profileId, month })}`, options);
  }
  getAnalytics(profileId, range = {}, options = {}) {
    return this.request(`/api/v1/analytics${queryString({ profile_id: profileId, from: range.from, to: range.to, horizon: range.horizon })}`, options);
  }
  getRecurring(profileId, range = {}, options = {}) {
    return this.request(`/api/v1/recurring${queryString({ profile_id: profileId, from: range.from, to: range.to })}`, options);
  }
  getAnomalies(profileId, range = {}, options = {}) {
    return this.request(`/api/v1/anomalies${queryString({ profile_id: profileId, from: range.from, to: range.to })}`, options);
  }
  getForecast(profileId, range = {}, options = {}) {
    return this.request(`/api/v1/forecast${queryString({ profile_id: profileId, from: range.from, to: range.to, horizon: range.horizon })}`, options);
  }
  getInsights(profileId, range = {}, options = {}) {
    return this.request(`/api/v1/insights${queryString({ profile_id: profileId, from: range.from, to: range.to })}`, options);
  }
  getIndependentInsights(profileId, options = {}) {
    return this.request(`/api/v1/independent-insights${queryString({ profile_id: profileId })}`, options);
  }
  correctTransaction(profileId, transactionId, changes) {
    return this.request(`/api/v1/transactions/${encodeURIComponent(transactionId)}${queryString({ profile_id: profileId })}`, {
      method: "PATCH", body: changes,
    });
  }
  importSample(profileId, transactions) {
    return this.request("/api/v1/import/sample", {
      method: "POST", body: { profile_id: profileId, transactions },
    });
  }
  importSampleEmails(profileId, emails) {
    return this.request("/api/v1/import/sample", {
      method: "POST", body: { profile_id: profileId, emails },
    });
  }
  exportTransactions(profileId) {
    return this.request(`/api/v1/export/transactions.csv${queryString({ profile_id: profileId })}`, { responseType: "blob" });
  }
  deleteProfileData(profileId) {
    return this.request(`/api/v1/profiles/${encodeURIComponent(profileId)}/data`, { method: "DELETE" });
  }
  listIngestionRuns(profileId, options = {}) {
    return this.request(`/api/v1/ingestion-runs${queryString({ profile_id: profileId })}`, options);
  }
  getIngestionRun(profileId, runId, options = {}) {
    return this.request(`/api/v1/ingestion-runs/${encodeURIComponent(runId)}${queryString({ profile_id: profileId })}`, options);
  }
  retryIngestionRun(profileId, runId, { emails = [], force = false } = {}) {
    return this.request(`/api/v1/ingestion-runs/${encodeURIComponent(runId)}/retry`, {
      method: "POST",
      body: { profile_id: profileId, emails, force },
    });
  }
  getGmailStatus(profileId, options = {}) {
    return this.request(`/api/v1/auth/gmail/status${queryString({ profile_id: profileId })}`, options);
  }
  startGmailAuth(profileId) {
    return this.request(`/api/v1/auth/gmail/start${queryString({ profile_id: profileId })}`);
  }
  syncGmail(profileId) {
    return this.request("/api/v1/import/gmail", {
      method: "POST", body: { profile_id: profileId },
    });
  }
  disconnectGmail(profileId) {
    return this.request(`/api/v1/auth/gmail/disconnect${queryString({ profile_id: profileId })}`, { method: "POST" });
  }
  queryChat(profileId, question, range = {}, options = {}) {
    return this.request("/api/v1/chat/query", {
      ...options,
      method: "POST",
      body: {
        profile_id: profileId,
        question,
        ...(range.from ? { from: range.from } : {}),
        ...(range.to ? { to: range.to } : {}),
      },
    });
  }
  getMetrics(options = {}) { return this.request("/api/v1/metrics", { ...options, authenticated: false }); }
}

export function createApiClient(options) { return new ApiClient(options); }
