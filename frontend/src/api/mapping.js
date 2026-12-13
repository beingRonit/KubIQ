const CATEGORIES = new Set(["Groceries", "Food", "Travel", "Shopping", "Utilities", "Subscriptions", "EMI_Loan", "Health", "Other", "Transfer"]);
const TXN_TYPES = new Set(["SALARY", "OTHER_INCOME", "PURCHASE", "BILL", "SUBSCRIPTION", "EMI", "REFUND", "P2P_TRANSFER", "SELF_TRANSFER", "OTHER"]);

function requireArray(payload, name) {
  if (!payload || !Array.isArray(payload[name])) throw new TypeError(`API response must contain ${name}[]`);
  return payload[name];
}

export function mapApiTransaction(row) {
  if (!row || !Number.isInteger(row.id) || !Number.isInteger(row.profile_id) ||
      !Number.isSafeInteger(row.amount_paise) || row.amount_paise < 0 ||
      !["CREDIT", "DEBIT"].includes(row.direction) ||
      !/^\d{4}-\d{2}-\d{2}$/.test(row.txn_date) ||
      !CATEGORIES.has(row.category) || !TXN_TYPES.has(row.txn_type)) {
    throw new TypeError("API returned a transaction outside the documented KubIQ schema");
  }
  return {
    id: row.id,
    profileId: row.profile_id,
    emailId: row.email_id ?? null,
    date: row.txn_date,
    direction: row.direction,
    amountPaise: row.amount_paise,
    // Conversion is only for display formatting; calculations remain in paise.
    amount: row.amount_paise / 100,
    currency: row.currency,
    merchant: row.merchant_norm || row.merchant_raw || "Merchant unavailable",
    merchantRaw: row.merchant_raw ?? null,
    category: row.category,
    txnType: row.txn_type,
    type: row.direction === "CREDIT" ? "Income" : "Expense",
    referenceId: row.reference_id ?? null,
    dedupGroupId: row.dedup_group_id ?? null,
    linkedTxnId: row.linked_txn_id ?? null,
    isPrimary: Boolean(row.is_primary),
    countsInTotals: Boolean(row.counts_in_totals),
    extractionConfidence: row.extraction_confidence ?? null,
    categoryConfidence: row.category_confidence ?? null,
    userCorrected: Boolean(row.user_corrected),
    processingStatus: row.processing_status ?? null,
  };
}

export function mapTransactionList(payload) {
  return requireArray(payload, "items").map(mapApiTransaction);
}

export function mapAnalytics(payload, transactions) {
  if (!payload || !Array.isArray(payload.recurring) || !Array.isArray(payload.anomalies) ||
      !Array.isArray(payload.forecasts) || !Array.isArray(payload.insights)) {
    throw new TypeError("Analytics response is missing one or more supported result lists");
  }
  const txnById = new Map(transactions.map((txn) => [txn.id, txn]));
  const recurring = payload.recurring.map((row) => ({
    id: row.id,
    merchant: row.merchant_norm,
    periodType: row.period_type,
    frequency: row.period_type?.toLowerCase(),
    typicalAmountPaise: row.typical_amount_paise,
    lastAmountPaise: row.last_amount_paise,
    firstSeen: row.first_seen,
    lastSeen: row.last_seen,
    nextExpected: row.next_expected,
    occurrences: row.occurrences,
    status: row.status,
    confidence: row.confidence,
  }));
  const anomalies = payload.anomalies.map((row) => {
    const transaction = txnById.get(row.transaction_id);
    return {
      id: row.id,
      transactionId: row.transaction_id,
      type: row.anomaly_type,
      method: row.method,
      score: row.score,
      reason: row.reason,
      transaction,
    };
  });
  const forecasts = payload.forecasts.map((row) => ({
    id: row.id,
    month: row.target_month,
    metric: row.metric,
    model: row.model,
    predictedPaise: row.predicted_paise,
  }));
  const insights = payload.insights.map((row) => ({
    id: row.id,
    kind: row.kind,
    text: row.text,
    evidenceTransactionIds: Array.isArray(row.evidence_transaction_ids) ? row.evidence_transaction_ids : [],
  }));
  return { recurring, anomalies, forecasts, insights, range: payload.range ?? null };
}

export function toSampleTransaction(row) {
  const credit = row.type === "Income";
  const category = CATEGORIES.has(row.category) ? row.category : "Other";
  let txnType = "PURCHASE";
  if (credit) txnType = /^salary$/i.test(row.merchant) ? "SALARY" : "OTHER_INCOME";
  else if (category === "Subscriptions") txnType = "SUBSCRIPTION";
  else if (category === "Utilities") txnType = "BILL";
  if (!CATEGORIES.has(category) || !TXN_TYPES.has(txnType)) throw new TypeError("Sample record does not match KubIQ taxonomy");
  return {
    source_message_id: `frontend-demo-${row.id}`,
    direction: credit ? "CREDIT" : "DEBIT",
    amount_paise: Math.round(Math.abs(row.amount) * 100),
    currency: "INR",
    txn_date: row.date,
    merchant_raw: row.merchant,
    merchant_norm: row.merchant.trim().toUpperCase(),
    reference_id: null,
    category,
    txn_type: txnType,
  };
}

export function mapSummary(payload) {
  if (!payload || !Number.isSafeInteger(payload.income_paise) ||
      !Number.isSafeInteger(payload.expense_paise) || !Number.isSafeInteger(payload.net_paise) ||
      !Array.isArray(payload.by_category)) {
    throw new TypeError("Summary response is missing valid integer-paise fields");
  }
  return {
    month: payload.month,
    incomePaise: payload.income_paise,
    expensePaise: payload.expense_paise,
    netPaise: payload.net_paise,
    refundsUnlinkedPaise: payload.refunds_unlinked_paise ?? 0,
    byCategory: payload.by_category.map((row) => ({ category: row.category, expensePaise: row.expense_paise })),
    excluded: payload.excluded ?? {},
  };
}

export function mapChatResponse(payload) {
  if (!payload || typeof payload.answer !== "string" || typeof payload.intent !== "string") {
    throw new TypeError("Chat response is missing required answer or intent fields");
  }
  // A blank answer is a failed turn, not a successful empty reply: the UI must
  // never render an empty assistant card for a 200 response.
  if (!payload.answer.trim() || !payload.intent.trim()) {
    throw new TypeError("Chat response did not include a visible answer");
  }
  return {
    profileId: payload.profile_id,
    answer: payload.answer,
    intent: payload.intent,
    period: payload.period ?? null,
    currency: payload.currency || "INR",
    data: payload.data ?? {},
    evidenceTransactionIds: Array.isArray(payload.evidence_transaction_ids) ? payload.evidence_transaction_ids : [],
    limitations: Array.isArray(payload.limitations) ? payload.limitations : [],
  };
}

// Evidence rows from the context and from the independent-insights payload use
// the same display fields, so one formatter keeps the two panels consistent.
export function evidenceDetail(record) {
  if (!record) return "Details unavailable";
  return `${record.date} · ${record.merchant} · ${record.currency} ${(record.amountPaise / 100).toFixed(2)}`;
}

// Independent analytics runs over the full profile history, so its evidence rows are
// returned by the backend instead of being looked up in the date-filtered list.
export function mapIndependentInsights(payload) {
  if (!payload || !Array.isArray(payload.insights)) {
    throw new TypeError("Independent insights response must contain insights[]");
  }
  const evidence = new Map();
  for (const row of Array.isArray(payload.evidence_transactions) ? payload.evidence_transactions : []) {
    if (!Number.isInteger(row?.id) || !Number.isSafeInteger(row.amount_paise)) continue;
    evidence.set(String(row.id), {
      id: row.id,
      date: row.txn_date,
      direction: row.direction,
      merchant: row.merchant || "Merchant unavailable",
      amountPaise: row.amount_paise,
      currency: row.currency || "INR",
      category: row.category,
    });
  }
  return {
    insights: payload.insights.map((item) => ({
      kind: item.kind,
      text: item.text,
      evidenceTransactionIds: Array.isArray(item.evidence_transaction_ids) ? item.evidence_transaction_ids : [],
    })),
    summary: payload.summary ?? null,
    evidence,
  };
}
