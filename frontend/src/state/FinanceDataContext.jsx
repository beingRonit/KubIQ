import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { mapAnalytics, mapIndependentInsights, mapSummary, mapTransactionList } from "../api/mapping.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { DEMO_MODE } from "../config/demoMode.js";
import { demoTransactions, demoRecurring, demoAnomalies } from "../data/demoTransactions.js";

const FinanceDataContext = createContext(null);

function toPreviewTransaction(row) {
  const category = row.category === "Housing" ? "Other" : row.category;
  const txnType = row.type === "Income"
    ? (row.merchant === "Salary" ? "SALARY" : "OTHER_INCOME")
    : category === "Subscriptions" ? "SUBSCRIPTION"
      : category === "Utilities" ? "BILL" : "PURCHASE";

  return {
    id: row.id,
    profileId: -1,
    emailId: null,
    date: row.date,
    direction: row.amount >= 0 ? "CREDIT" : "DEBIT",
    amountPaise: Math.round(Math.abs(row.amount) * 100),
    amount: Math.abs(row.amount),
    currency: "INR",
    merchant: row.merchant,
    merchantRaw: row.merchant,
    referenceId: null,
    dedupGroupId: null,
    linkedTxnId: null,
    category,
    txnType,
    type: row.type,
    isPrimary: true,
    countsInTotals: true,
    extractionConfidence: null,
    categoryConfidence: null,
    userCorrected: false,
    processingStatus: "DEMO",
  };
}

const PREVIEW_TRANSACTIONS = demoTransactions.map(toPreviewTransaction);

function inDateRange(txn, range) {
  return (!range.from || txn.date >= range.from) &&
    (!range.to || txn.date <= range.to);
}

function makePreviewSummary(transactions, month) {
  const rows = transactions.filter((txn) => txn.date.startsWith(month));
  const incomePaise = rows
    .filter((txn) => txn.direction === "CREDIT")
    .reduce((sum, txn) => sum + txn.amountPaise, 0);
  const expenseRows = rows.filter((txn) => txn.direction === "DEBIT");
  const expensePaise = expenseRows.reduce((sum, txn) => sum + txn.amountPaise, 0);
  const categoryTotals = new Map();

  for (const txn of expenseRows) {
    categoryTotals.set(
      txn.category,
      (categoryTotals.get(txn.category) || 0) + txn.amountPaise
    );
  }

  return {
    month,
    incomePaise,
    expensePaise,
    netPaise: incomePaise - expensePaise,
    refundsUnlinkedPaise: 0,
    byCategory: Array.from(categoryTotals, ([category, amount]) => ({
      category,
      expensePaise: amount,
    })),
    excluded: { transfers: 0, duplicates: 0, pending_review: 0 },
  };
}

function makePreviewRecurring() {
  return demoRecurring.map((row) => ({
    id: row.id,
    merchant: row.merchant,
    periodType: row.frequency.toUpperCase() === "ANNUAL"
      ? "ANNUAL" : row.frequency.toUpperCase(),
    frequency: row.frequency,
    typicalAmountPaise: Math.round(row.amount * 100),
    lastAmountPaise: Math.round(row.amount * 100),
    firstSeen: row.lastDate,
    lastSeen: row.lastDate,
    nextExpected: row.nextDate,
    occurrences: null,
    status: row.status.toUpperCase(),
    confidence: null,
  }));
}

function PreviewFinanceDataProvider({ children }) {
  const { client, profile } = useAuth();
  const [dateRange, setDateRange] = useState({ from: "", to: "" });
  const [selectedMonth, setSelectedMonth] = useState("2025-06");
  const [transactions, setTransactions] = useState(() => PREVIEW_TRANSACTIONS);
  const [revision, setRevision] = useState(0);

  const filteredTransactions = useMemo(
    () => transactions.filter((txn) => inDateRange(txn, dateRange)),
    [transactions, dateRange]
  );

  const availableMonths = useMemo(
    () => Array.from(new Set(filteredTransactions.map((txn) => txn.date.slice(0, 7)))).sort().reverse(),
    [filteredTransactions]
  );

  const activeMonth = availableMonths.includes(selectedMonth)
    ? selectedMonth : (availableMonths[0] || selectedMonth);

  const summary = useMemo(
    () => makePreviewSummary(filteredTransactions, activeMonth),
    [filteredTransactions, activeMonth]
  );

  const anomalies = useMemo(() => demoAnomalies.map((row) => ({
    id: row.id,
    transactionId: row.transactionId,
    type: row.type,
    method: "ILLUSTRATIVE",
    score: null,
    reason: row.explanation,
    transaction: null,
  })), []);

  const recurring = useMemo(makePreviewRecurring, []);

  const correctTransaction = useCallback(async (transactionId, changes) => {
    setTransactions((current) => current.map((txn) => {
      if (String(txn.id) !== String(transactionId)) return txn;
      return {
        ...txn,
        ...(changes.category ? { category: changes.category } : {}),
        ...(changes.txn_type ? { txnType: changes.txn_type } : {}),
        userCorrected: true,
      };
    }));
    setRevision((value) => value + 1);
  }, []);

  const blockedImport = useCallback(async () => {
    throw new Error("Imports are unavailable in local demo preview mode.");
  }, []);

  const exportTransactions = useCallback(() => {
    const headers = [
      "id", "date", "merchant", "direction", "amount", "currency",
      "category", "txnType", "userCorrected",
    ];
    const escapeCsv = (value) => `"${String(value ?? "").replace(/"/g, '""')}"`;
    const lines = [
      headers.join(","),
      ...filteredTransactions.map((txn) => headers.map((key) => escapeCsv(
        key === "amount" ? (txn.amountPaise / 100).toFixed(2) : txn[key]
      )).join(",")),
    ];
    return {
      blob: new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" }),
      filename: "kubiq-demo-transactions.csv",
    };
  }, [filteredTransactions]);

  const deleteProfileData = useCallback(async () => {
    throw new Error("Profile deletion is unavailable in local demo preview mode.");
  }, []);

  const value = useMemo(() => ({
    transactions: filteredTransactions,
    summary,
    recurring,
    anomalies,
    forecasts: [],
    insights: [],
    independentInsights: [],
    independentInsightsSummary: null,
    independentInsightsEvidence: new Map(),
    independentInsightsLoading: false,
    independentInsightsError: "Full-history insights are unavailable in offline Preview Mode.",
    analyticsRange: null,
    loading: false,
    error: null,
    client,
    profile,
    dateRange,
    setDateRange,
    selectedMonth: activeMonth,
    availableMonths,
    setSelectedMonth,
    refresh: async () => {},
    correctTransaction,
    importSample: blockedImport,
    importSampleEmails: blockedImport,
    exportTransactions,
    deleteProfileData,
    demoMode: true,
    revision,
  }), [
    filteredTransactions, summary, recurring, anomalies, client, profile,
    dateRange, activeMonth, availableMonths, correctTransaction,
    blockedImport, exportTransactions, deleteProfileData, revision,
  ]);

  return (
    <FinanceDataContext.Provider value={value}>
      {children}
    </FinanceDataContext.Provider>
  );
}

function ApiFinanceDataProvider({ children }) {
  const { client, logout, profile } = useAuth();
  const [dateRange, setDateRange] = useState({ from: "", to: "" });
  const [selectedMonth, setSelectedMonth] = useState("");
  const [data, setData] = useState({
    transactions: null, summary: null, recurring: [], anomalies: [], forecasts: [], insights: [],
    independentInsights: [], independentInsightsSummary: null, independentInsightsEvidence: new Map(),
    independentInsightsLoading: false, independentInsightsError: null,
    analyticsRange: null, loading: true, error: null,
  });
  const requestVersion = useRef(0);
  const selectedMonthRef = useRef("");
  selectedMonthRef.current = selectedMonth;

  const load = useCallback(async (signal) => {
    const version = ++requestVersion.current;
    setData((current) => ({
      ...current,
      loading: true,
      error: null,
      independentInsightsLoading: true,
      independentInsightsError: null,
    }));
    try {
      const transactionsPayload = await client.listTransactions(profile.id, dateRange, { signal });
      const transactions = mapTransactionList(transactionsPayload);
      const months = Array.from(new Set(transactions.map((txn) => txn.date.slice(0, 7)))).sort().reverse();
      const activeMonth = months.includes(selectedMonthRef.current)
        ? selectedMonthRef.current
        : (months[0] || "");
      const independentPromise = client.getIndependentInsights(profile.id, { signal })
        .then((payload) => ({ data: mapIndependentInsights(payload), error: null }))
        .catch((error) => ({ data: null, error }));
      const [summaryPayload, analyticsPayload] = await Promise.all([
        activeMonth ? client.getSummary(profile.id, activeMonth, { signal }) : Promise.resolve(null),
        client.getAnalytics(profile.id, dateRange, { signal }),
      ]);
      if (version !== requestVersion.current) return;
      const analytics = mapAnalytics(analyticsPayload, transactions);
      if (activeMonth !== selectedMonthRef.current) setSelectedMonth(activeMonth);
      setData((current) => ({
        ...current,
        transactions,
        summary: summaryPayload ? mapSummary(summaryPayload) : null,
        recurring: analytics.recurring,
        anomalies: analytics.anomalies,
        forecasts: analytics.forecasts,
        insights: analytics.insights,
        analyticsRange: analytics.range,
        loading: false,
        error: null,
      }));

      const independentResult = await independentPromise;
      if (version !== requestVersion.current) return;
      if (independentResult.error) {
        const independentError = independentResult.error;
        if (independentError?.name === "AbortError") return;
        if (independentError.status === 401) logout();
        setData((current) => ({
          ...current,
          independentInsightsLoading: false,
          independentInsightsError: independentError.message || "Unable to load full-history insights.",
        }));
      } else {
        const independent = independentResult.data;
        setData((current) => ({
          ...current,
          independentInsights: independent.insights,
          independentInsightsSummary: independent.summary,
          independentInsightsEvidence: independent.evidence,
          independentInsightsLoading: false,
          independentInsightsError: null,
        }));
      }
    } catch (error) {
      if (error?.name === "AbortError" || version !== requestVersion.current) return;
      if (error.status === 401) logout();
      setData((current) => ({
        ...current,
        loading: false,
        error: error.message || "Unable to load profile data.",
        independentInsightsLoading: false,
        independentInsightsError: current.independentInsightsError || "Unable to load full-history insights.",
      }));
    }
  }, [client, profile.id, dateRange, logout]);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => {
      requestVersion.current += 1;
      controller.abort();
    };
  }, [load]);

  const changeMonth = useCallback(async (month) => {
    setSelectedMonth(month);
    if (!month) {
      setData((current) => ({ ...current, summary: null }));
      return;
    }
    try {
      const summaryPayload = await client.getSummary(profile.id, month);
      setData((current) => ({ ...current, summary: mapSummary(summaryPayload), error: null }));
    } catch (error) {
      if (error.status === 401) logout();
      setData((current) => ({ ...current, error: error.message || "Unable to load month summary." }));
    }
  }, [client, profile.id, logout]);

  const correctTransaction = useCallback(async (transactionId, changes) => {
    await client.correctTransaction(profile.id, transactionId, changes);
    await load();
  }, [client, profile.id, load]);

  const importSample = useCallback(async (payloadTransactions) => {
    const result = await client.importSample(profile.id, payloadTransactions);
    await load();
    return result;
  }, [client, profile.id, load]);

  const importSampleEmails = useCallback(async (emails) => {
    const result = await client.importSampleEmails(profile.id, emails);
    await load();
    return result;
  }, [client, profile.id, load]);

  const exportTransactions = useCallback(() => client.exportTransactions(profile.id), [client, profile.id]);

  const deleteProfileData = useCallback(async () => {
    const result = await client.deleteProfileData(profile.id);
    logout();
    return result;
  }, [client, profile.id, logout]);

  const availableMonths = useMemo(() => {
    if (!data.transactions) return [];
    return Array.from(new Set(data.transactions.map((txn) => txn.date.slice(0, 7)))).sort().reverse();
  }, [data.transactions]);

  const value = useMemo(() => ({
    ...data,
    client,
    profile,
    dateRange,
    setDateRange,
    selectedMonth,
    availableMonths,
    setSelectedMonth: changeMonth,
    refresh: () => load(),
    correctTransaction,
    importSample,
    importSampleEmails,
    exportTransactions,
    deleteProfileData,
    demoMode: false,
  }), [data, client, profile, dateRange, selectedMonth, availableMonths, changeMonth, load, correctTransaction, importSample, importSampleEmails, exportTransactions, deleteProfileData]);
  return <FinanceDataContext.Provider value={value}>{children}</FinanceDataContext.Provider>;
}

export function FinanceDataProvider({ children }) {
  return DEMO_MODE
    ? <PreviewFinanceDataProvider>{children}</PreviewFinanceDataProvider>
    : <ApiFinanceDataProvider>{children}</ApiFinanceDataProvider>;
}

export function useFinanceData() {
  const value = useContext(FinanceDataContext);
  if (!value) throw new Error("useFinanceData must be used within FinanceDataProvider");
  return value;
}
