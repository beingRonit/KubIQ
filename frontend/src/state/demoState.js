import { demoTransactions, demoRecurring, demoAnomalies } from "../data/demoTransactions.js";

export const createInitialDemoState = () => ({
  transactions: demoTransactions.map((row) => ({ ...row })),
  recurring: demoRecurring.map((row) => ({ ...row })),
  anomalies: demoAnomalies.map((row) => ({ ...row })),
});

export function demoDataReducer(state, action) {
  switch (action.type) {
    case "transaction/update":
      return {
        ...state,
        transactions: state.transactions.map((row) =>
          row.id === action.id ? { ...row, ...action.patch, id: row.id } : row,
        ),
      };
    // Loading the sample set replaces the current transaction set. It is idempotent.
    case "sample/import":
      return { ...state, transactions: demoTransactions.map((row) => ({ ...row })) };
    case "demo/reset":
      return createInitialDemoState();
    default:
      return state;
  }
}

export function calculateKpis(transactions, anomalies = []) {
  const income = transactions.filter((row) => row.type === "Income" && row.amount > 0)
    .reduce((sum, row) => sum + row.amount, 0);
  const expenses = transactions.filter((row) => row.type === "Expense" && row.amount < 0)
    .reduce((sum, row) => sum + Math.abs(row.amount), 0);
  return { income, expenses, netCashFlow: income - expenses, anomalyCount: anomalies.length };
}

export function calculateCategoryExpenses(transactions) {
  const expenses = transactions.filter((row) => row.type === "Expense" && row.amount < 0);
  const total = expenses.reduce((sum, row) => sum + Math.abs(row.amount), 0);
  const byCategory = expenses.reduce((map, row) => {
    map.set(row.category, (map.get(row.category) ?? 0) + Math.abs(row.amount));
    return map;
  }, new Map());
  return [...byCategory].map(([category, amount]) => ({
    category, total: amount, percent: total ? amount / total * 100 : 0,
  })).sort((a, b) => b.total - a.total);
}
