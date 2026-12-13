import test from "node:test";
import assert from "node:assert/strict";
import { ApiClient, ApiError, configuredApiUrl } from "../src/api/client.js";
import { evidenceDetail, mapAnalytics, mapApiTransaction, mapChatResponse, mapIndependentInsights, mapSummary, mapTransactionList, toSampleTransaction } from "../src/api/mapping.js";

function jsonResponse(status, body, headers = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

test("configuredApiUrl defaults to local backend without trailing slash", () => {
  assert.equal(configuredApiUrl(), "http://127.0.0.1:8000");
  const client = new ApiClient({ baseUrl: "http://localhost:8000/", fetchImpl: async () => jsonResponse(200, {}) });
  assert.equal(client.baseUrl, "http://localhost:8000");
});

test("ApiClient attaches bearer token for authenticated routes and omits for metrics", async () => {
  const calls = [];
  const client = new ApiClient({
    baseUrl: "http://localhost:8000",
    token: "profile-one-secret",
    fetchImpl: async (url, init) => {
      calls.push({ url, auth: init.headers.get("Authorization"), method: init.method });
      return jsonResponse(200, { items: [] });
    },
  });

  await client.getProfiles();
  await client.getMetrics();
  assert.equal(calls[0].url, "http://localhost:8000/api/v1/profiles");
  assert.equal(calls[0].auth, "Bearer profile-one-secret");
  assert.equal(calls[1].url, "http://localhost:8000/api/v1/metrics");
  assert.equal(calls[1].auth, null);
});

test("ApiClient parses 401/404/422/500/501 errors and invokes onUnauthorized on 401", async () => {
  let unauthorizedCount = 0;
  for (const [status, code, message] of [
    [401, "UNAUTHORIZED", "Invalid credentials."],
    [404, "NOT_FOUND", "Profile not found."],
    [422, "UNSUPPORTED_CURRENCY", "financial analytics currently support INR transactions only."],
    [500, "DATABASE_ERROR", "A database operation failed."],
    [501, "DISABLED", "Email-provider import is disabled in this Phase 1 build."],
  ]) {
    const client = new ApiClient({
      token: "tok",
      onUnauthorized: () => { unauthorizedCount += 1; },
      fetchImpl: async () => jsonResponse(status, { error: { code, message } }),
    });
    await assert.rejects(
      () => client.getProfiles(),
      (err) => err instanceof ApiError && err.status === status && err.code === code && err.message === message,
    );
  }
  assert.equal(unauthorizedCount, 1);
});

test("ApiClient rethrows AbortError without wrapping as network error", async () => {
  const abortErr = new Error("Aborted");
  abortErr.name = "AbortError";
  const client = new ApiClient({
    token: "tok",
    fetchImpl: async () => { throw abortErr; },
  });
  await assert.rejects(() => client.getProfiles(), (err) => err.name === "AbortError");
});

test("ApiClient supports transaction filters, PATCH correction, sample imports, CSV blob, and delete", async () => {
  const calls = [];
  const client = new ApiClient({
    baseUrl: "http://127.0.0.1:8000",
    token: "tok",
    fetchImpl: async (url, init) => {
      calls.push({ url, method: init.method, body: init.body });
      if (url.includes("/export/transactions.csv")) {
        return new Response("id,amount_paise\n1,1299\n", {
          status: 200,
          headers: {
            "Content-Type": "text/csv",
            "Content-Disposition": "attachment; filename=transactions.csv",
          },
        });
      }
      return jsonResponse(200, { ok: true });
    },
  });

  await client.listTransactions(3, { from: "2025-01-01", to: "2025-01-31", category: "Food" });
  await client.correctTransaction(3, 42, { category: "Utilities", txn_type: "BILL" });
  await client.importSample(3, [{ source_message_id: "m1" }]);
  await client.importSampleEmails(3, [{ message_id: "e1" }]);
  await client.getForecast(3, { from: "2025-01-01", to: "2025-02-28", horizon: 6 });
  await client.getRecurring(3);
  await client.getAnomalies(3);
  await client.getInsights(3);
  const csv = await client.exportTransactions(3);
  await client.deleteProfileData(3);

  assert.equal(calls[0].url, "http://127.0.0.1:8000/api/v1/transactions?profile_id=3&from=2025-01-01&to=2025-01-31&category=Food");
  assert.equal(calls[1].method, "PATCH");
  assert.equal(calls[1].url, "http://127.0.0.1:8000/api/v1/transactions/42?profile_id=3");
  assert.equal(JSON.parse(calls[2].body).transactions[0].source_message_id, "m1");
  assert.equal(JSON.parse(calls[3].body).emails[0].message_id, "e1");
  assert.equal(calls[4].url, "http://127.0.0.1:8000/api/v1/forecast?profile_id=3&from=2025-01-01&to=2025-02-28&horizon=6");
  assert.equal(calls[5].url, "http://127.0.0.1:8000/api/v1/recurring?profile_id=3");
  assert.equal(calls[6].url, "http://127.0.0.1:8000/api/v1/anomalies?profile_id=3");
  assert.equal(calls[7].url, "http://127.0.0.1:8000/api/v1/insights?profile_id=3");
  assert.equal(csv.filename, "transactions.csv");
  assert.equal(await csv.blob.text(), "id,amount_paise\n1,1299\n");
  assert.equal(calls[9].method, "DELETE");
  assert.equal(calls[9].url, "http://127.0.0.1:8000/api/v1/profiles/3/data");
});

test("mapping functions preserve integer paise, taxonomy, and reject malformed payloads", () => {
  const txns = mapTransactionList({
    items: [
      {
        id: 10,
        profile_id: 1,
        email_id: 5,
        direction: "DEBIT",
        amount_paise: 12500,
        currency: "INR",
        txn_date: "2025-01-10",
        merchant_raw: "Cafe",
        merchant_norm: "CAFE",
        category: "Food",
        txn_type: "PURCHASE",
        is_primary: 1,
        counts_in_totals: 1,
        user_corrected: 0,
      },
    ],
  });
  assert.equal(txns[0].amountPaise, 12500);
  assert.equal(txns[0].currency, "INR");
  assert.equal(txns[0].isPrimary, true);

  const summary = mapSummary({
    month: "2025-01",
    income_paise: 500000,
    expense_paise: 12500,
    net_paise: 487500,
    refunds_unlinked_paise: 500,
    by_category: [{ category: "Food", expense_paise: 12500 }],
    excluded: { transfers: 1, duplicates: 2 },
  });
  assert.equal(summary.refundsUnlinkedPaise, 500);
  assert.equal(summary.netPaise, 487500);

  const analytics = mapAnalytics({
    recurring: [{ id: 1, merchant_norm: "CAFE", period_type: "MONTHLY", typical_amount_paise: 12500, last_amount_paise: 12500, first_seen: "2025-01-10", last_seen: "2025-01-10", next_expected: "2025-02-10", occurrences: 3, status: "ACTIVE", confidence: null }],
    anomalies: [{ id: 2, transaction_id: 10, anomaly_type: "AMOUNT_SPIKE", method: "ANOMALY_DETECTION", score: 4.1, reason: "Flagged by analytics" }],
    forecasts: [{ id: 3, target_month: "2025-02", metric: "EXPENSE", model: "recurring_aware", predicted_paise: 12500 }],
    insights: [{ id: 4, kind: "UNUSUAL_SPEND", text: "Cafe spike", evidence_transaction_ids: [10] }],
    range: { from: "2025-01-01", to: "2025-01-31" },
  }, txns);
  assert.equal(analytics.anomalies[0].transaction.id, 10);
  assert.deepEqual(analytics.insights[0].evidenceTransactionIds, [10]);
  assert.deepEqual(analytics.range, { from: "2025-01-01", to: "2025-01-31" });

  assert.throws(() => mapApiTransaction({ id: "bad" }));
  assert.throws(() => mapSummary({ income_paise: 1.5 }));
  assert.throws(() => mapAnalytics({}, []));

  const sample = toSampleTransaction({ id: "x1", type: "Expense", category: "Subscriptions", merchant: "Cloud", amount: -499, date: "2025-01-10" });
  assert.equal(sample.amount_paise, 49900);
  assert.equal(sample.txn_type, "SUBSCRIPTION");
});

test("ApiClient.queryChat and mapChatResponse handle grounded answers, unsupported intents, and errors", async () => {
  const calls = [];
  const client = new ApiClient({
    baseUrl: "http://127.0.0.1:8000",
    token: "tok",
    fetchImpl: async (url, init) => {
      calls.push({ url, method: init.method, body: JSON.parse(init.body) });
      return jsonResponse(200, {
        profile_id: 1,
        answer: "Your total expenses in 2025-03 were ₹360.00.",
        intent: "MONTHLY_SUMMARY",
        period: { from: "2025-03-01", to: "2025-03-31", month: "2025-03" },
        currency: "INR",
        data: { expense_paise: 36000 },
        evidence_transaction_ids: [10, 11],
        limitations: [],
      });
    },
  });

  const raw = await client.queryChat(1, "How much did I spend?", { from: "2025-03-01", to: "2025-03-31" });
  const mapped = mapChatResponse(raw);
  assert.equal(calls[0].url, "http://127.0.0.1:8000/api/v1/chat/query");
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].body.profile_id, 1);
  assert.equal(calls[0].body.from, "2025-03-01");
  assert.equal(mapped.intent, "MONTHLY_SUMMARY");
  assert.deepEqual(mapped.evidenceTransactionIds, [10, 11]);

  assert.throws(() => mapChatResponse({}));
});

test("ApiClient ingestion-run list, detail, and retry endpoints", async () => {  const calls = [];
  const client = new ApiClient({
    baseUrl: "http://127.0.0.1:8000",
    token: "tok",
    fetchImpl: async (url, init) => {
      calls.push({ url, method: init.method, body: init.body ? JSON.parse(init.body) : null });
      return jsonResponse(200, { id: 7, status: "COMPLETED", items: [] });
    },
  });

  await client.listIngestionRuns(1);
  await client.getIngestionRun(1, 7);
  await client.retryIngestionRun(1, 7, { emails: [{ message_id: "m1" }], force: true });

  assert.equal(calls[0].url, "http://127.0.0.1:8000/api/v1/ingestion-runs?profile_id=1");
  assert.equal(calls[1].url, "http://127.0.0.1:8000/api/v1/ingestion-runs/7?profile_id=1");
  assert.equal(calls[2].url, "http://127.0.0.1:8000/api/v1/ingestion-runs/7/retry");
  assert.equal(calls[2].method, "POST");
  assert.equal(calls[2].body.profile_id, 1);
  assert.equal(calls[2].body.force, true);
});

test("ApiClient login exchanges the local token and session routes use the session bearer", async () => {
  const calls = [];
  const anonymous = new ApiClient({
    baseUrl: "http://127.0.0.1:8000",
    fetchImpl: async (url, init) => {
      calls.push({ url, method: init.method, auth: init.headers.get("Authorization"), body: init.body ? JSON.parse(init.body) : null });
      return jsonResponse(200, { session_token: "fws_session-token", token_type: "Bearer", issued_at: "2026-01-01T00:00:00Z", expires_at: "2026-01-01T12:00:00Z", profile_id: 1, is_admin: false });
    },
  });
  const issued = await anonymous.login("local-profile-token");
  assert.equal(issued.session_token, "fws_session-token");
  assert.equal(calls[0].url, "http://127.0.0.1:8000/api/v1/auth/login");
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].body.token, "local-profile-token");
  assert.equal(calls[0].auth, null);

  const authenticated = new ApiClient({
    baseUrl: "http://127.0.0.1:8000",
    token: issued.session_token,
    fetchImpl: async (url, init) => {
      calls.push({ url, method: init.method, auth: init.headers.get("Authorization") });
      return jsonResponse(200, { revoked: true, session: true });
    },
  });
  await authenticated.getSession();
  await authenticated.logout();
  assert.equal(calls[1].url, "http://127.0.0.1:8000/api/v1/auth/session");
  assert.equal(calls[1].auth, "Bearer fws_session-token");
  assert.equal(calls[2].url, "http://127.0.0.1:8000/api/v1/auth/logout");
  assert.equal(calls[2].method, "POST");
  assert.equal(calls[2].auth, "Bearer fws_session-token");
});

test("login failures surface the API error without triggering the unauthorized handler", async () => {
  let unauthorizedCount = 0;
  const client = new ApiClient({
    onUnauthorized: () => { unauthorizedCount += 1; },
    fetchImpl: async () => jsonResponse(401, { error: { code: "UNAUTHORIZED", message: "Invalid credentials." } }),
  });
  await assert.rejects(
    () => client.login("wrong-token"),
    (err) => err instanceof ApiError && err.status === 401 && err.code === "UNAUTHORIZED" && err.message === "Invalid credentials.",
  );
  assert.equal(unauthorizedCount, 0);
});

test("ApiClient binds the default native fetch receiver", async () => {
  const original = globalThis.fetch;
  globalThis.fetch = function nativeLikeFetch() {
    if (this === undefined || this === null) throw new TypeError("Illegal invocation");
    return Promise.resolve(jsonResponse(200, { items: [{ id: 1, name: "Profile", source_type: "sample" }] }));
  };
  try {
    const client = new ApiClient({ token: "fws_bound" });
    const payload = await client.getProfiles();
    assert.equal(payload.items.length, 1);
  } finally {
    globalThis.fetch = original;
  }
});

test("ApiClient also parses native FastAPI detail errors", async () => {
  const stringDetail = new ApiClient({
    fetchImpl: async () => jsonResponse(422, { detail: "month must use YYYY-MM" }),
  });
  await assert.rejects(
    () => stringDetail.getSummary(1, "2025-3"),
    (err) => err instanceof ApiError && err.status === 422 && err.message === "month must use YYYY-MM",
  );

  const validationDetail = new ApiClient({
    fetchImpl: async () => jsonResponse(422, { detail: [{ type: "int_parsing", msg: "Input should be a valid integer" }] }),
  });
  await assert.rejects(
    () => validationDetail.getProfiles(),
    (err) => err instanceof ApiError && err.message === "Input should be a valid integer",
  );
});

test("ApiClient returns the principal from GET /auth/session for restore validation", async () => {
  let seenAuth = null;
  const client = new ApiClient({
    token: "fws_restored",
    fetchImpl: async (url, init) => {
      seenAuth = init.headers.get("Authorization");
      return jsonResponse(200, { profile_id: 2, is_admin: false, session: true, expires_at: "2026-01-01T12:00:00Z" });
    },
  });
  const info = await client.getSession();
  assert.equal(seenAuth, "Bearer fws_restored");
  assert.equal(info.session, true);
  assert.equal(info.profile_id, 2);
});


test("ApiClient requests authenticated independent analytics insight results for the active profile", async () => {
  let captured;
  const client = new ApiClient({
    baseUrl: "http://127.0.0.1:8000",
    token: "session-token",
    fetchImpl: async (url, init) => {
      captured = { url, auth: init.headers.get("Authorization"), method: init.method };
      return jsonResponse(200, {
        profile_id: 7,
        insights: [],
        summary: { input_transactions: 0, processed_transactions: 0, primary_transactions: 0, recurring_series: 0, anomalies: 0, insights: 0 },
      });
    },
  });

  const result = await client.getIndependentInsights(7);
  assert.equal(captured.url, "http://127.0.0.1:8000/api/v1/independent-insights?profile_id=7");
  assert.equal(captured.auth, "Bearer session-token");
  assert.equal(captured.method, "GET");
  assert.deepEqual(result.insights, []);
});


test("mapIndependentInsights exposes full-history evidence returned by the backend", () => {
  const mapped = mapIndependentInsights({
    profile_id: 3,
    insights: [{ kind: "BILL_INCREASE", text: "bill rose", evidence_transaction_ids: [9, 8] }],
    summary: { insights: 1, processed_transactions: 2 },
    evidence_transactions: [
      { id: 9, txn_date: "2025-04-10", direction: "DEBIT", amount_paise: 19000, currency: "INR", category: "Utilities", merchant: "METRO POWER" },
      { id: 8, txn_date: "2025-03-10", direction: "DEBIT", amount_paise: 11000, currency: "INR", category: "Utilities", merchant: "METRO POWER" },
    ],
  });

  assert.equal(mapped.insights.length, 1);
  assert.deepEqual(mapped.insights[0].evidenceTransactionIds, [9, 8]);
  assert.equal(mapped.summary.processed_transactions, 2);
  assert.equal(mapped.evidence.size, 2);
  assert.deepEqual(mapped.evidence.get("9"), {
    id: 9,
    date: "2025-04-10",
    direction: "DEBIT",
    merchant: "METRO POWER",
    amountPaise: 19000,
    currency: "INR",
    category: "Utilities",
  });
});


test("mapIndependentInsights rejects a response without insights[]", () => {
  assert.throws(() => mapIndependentInsights({ summary: {} }), TypeError);
  assert.throws(() => mapIndependentInsights(null), TypeError);
});


test("evidenceDetail renders context evidence and out-of-range backend evidence alike", () => {
  const fromContext = { date: "2025-03-10", merchant: "BISTRO", currency: "INR", amountPaise: 25000 };
  const fromBackend = { id: 9, date: "2025-04-10", merchant: "METRO POWER", currency: "INR", amountPaise: 19000 };

  assert.equal(evidenceDetail(fromContext), "2025-03-10 · BISTRO · INR 250.00");
  assert.equal(evidenceDetail(fromBackend), "2025-04-10 · METRO POWER · INR 190.00");
  assert.equal(evidenceDetail(undefined), "Details unavailable");
});
