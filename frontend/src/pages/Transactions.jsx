import { useMemo, useState } from "react";
import { sileo } from "sileo";
import { useFinanceData } from "../state/FinanceDataContext.jsx";
import SearchField from "../components/ui/SearchField.jsx";
import Select from "../components/ui/Select.jsx";
import { categoryColor } from "../lib/chartColors.js";
import usePageMeta from "../app/usePageMeta.js";

const CATEGORIES = [
  "Groceries", "Food", "Travel", "Shopping", "Utilities",
  "Subscriptions", "EMI_Loan", "Health", "Other", "Transfer",
];
const TXN_TYPES = [
  "SALARY", "OTHER_INCOME", "PURCHASE", "BILL", "SUBSCRIPTION",
  "EMI", "REFUND", "P2P_TRANSFER", "SELF_TRANSFER", "OTHER",
];

const money = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatAmount(amountPaise) {
  return money.format(amountPaise / 100);
}

export default function Transactions() {
  const { transactions, loading, correctTransaction, exportTransactions } = useFinanceData();
  const [categoryFilter, setCategoryFilter] = useState("");
  const [directionFilter, setDirectionFilter] = useState("");
  const [search, setSearch] = useState("");
  const [editingId, setEditingId] = useState(null);
  const [draftCategory, setDraftCategory] = useState("Other");
  const [draftType, setDraftType] = useState("PURCHASE");
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);

  usePageMeta(
    "Transactions | KubIQ",
    "Review, search and filter the transactions recorded in your selected profile."
  );

  const rows = useMemo(() => {
    const list = transactions ?? [];
    const query = search.trim().toLowerCase();
    return list.filter((txn) => {
      if (categoryFilter && txn.category !== categoryFilter) return false;
      if (directionFilter && txn.direction !== directionFilter) return false;
      if (query && !`${txn.merchant} ${txn.merchantRaw || ""} ${txn.referenceId || ""}`.toLowerCase().includes(query)) return false;
      return true;
    });
  }, [transactions, categoryFilter, directionFilter, search]);

  function startEdit(txn) {
    setEditingId(txn.id);
    setDraftCategory(txn.category);
    setDraftType(txn.txnType);
  }

  async function saveEdit(transactionId) {
    setSaving(true);
    try {
      await correctTransaction(transactionId, { category: draftCategory, txn_type: draftType });
      setEditingId(null);
      sileo.success({ title: "Transaction updated", description: "Analytics recomputed with the new category." });
    } catch (error) {
      sileo.error({ title: "Could not update transaction", description: error.message || "Please try again." });
    } finally {
      setSaving(false);
    }
  }

  async function handleExport() {
    setExporting(true);
    try {
      const { blob, filename } = await exportTransactions();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename || "transactions.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      sileo.success({ title: "Export ready", description: `Downloaded ${filename || "transactions.csv"}.` });
    } catch (error) {
      sileo.error({ title: "Export failed", description: error.message || "CSV export failed." });
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="eyebrow">Your activity</p>
          <h1 className="page-title mt-1">Transactions</h1>
          <p className="page-subtitle">
            Review, search and filter the transactions recorded in your selected profile.
          </p>
        </div>
        <button type="button" onClick={handleExport} disabled={exporting} className="btn btn-secondary w-fit">
          {exporting ? "Exporting…" : "Export CSV"}
        </button>
      </header>

      <section className="card flex flex-wrap items-end gap-3 p-4" aria-label="Transaction filters">
        <div className="text-xs font-medium text-muted">
          <span className="block">Category</span>
          <Select
            className="mt-1"
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={setCategoryFilter}
            options={[
              { value: "", label: "All categories" },
              ...CATEGORIES.map((category) => ({ value: category, label: category })),
            ]}
          />
        </div>
        <div className="text-xs font-medium text-muted">
          <span className="block">Direction</span>
          <Select
            className="mt-1"
            aria-label="Filter by direction"
            value={directionFilter}
            onChange={setDirectionFilter}
            options={[
              { value: "", label: "All directions" },
              { value: "DEBIT", label: "DEBIT" },
              { value: "CREDIT", label: "CREDIT" },
            ]}
          />
        </div>
        <SearchField
          className="min-w-[220px] flex-1"
          label="Search merchant or reference"
          placeholder="Merchant or reference ID"
          value={search}
          onValueChange={setSearch}
        />
      </section>

      {loading && !transactions ? (
        <p role="status" className="empty-state">Loading transactions…</p>
      ) : rows.length === 0 ? (
        <p className="empty-state">No transactions match the active profile and filters.</p>
      ) : (
        <div className="table-shell">
          <table className="data-table min-w-[720px]">
            <thead>
              <tr>
                <th>Date</th>
                <th>Merchant</th>
                <th>Category</th>
                <th className="hidden lg:table-cell">Type</th>
                <th className="hidden xl:table-cell">Direction</th>
                <th>Amount</th>
                <th className="hidden md:table-cell">Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((txn) => {
                const isEditing = editingId === txn.id;
                return (
                  <tr key={txn.id} className="transition-colors hover:bg-subtle">
                    <td className="whitespace-nowrap tabular-nums text-muted">{txn.date}</td>
                    <td>
                      <p className="font-medium text-ink">{txn.merchant}</p>
                      {txn.referenceId && <p className="mono mt-0.5 text-xs text-faint">Ref: {txn.referenceId}</p>}
                      <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted lg:hidden">
                        <span className="inline-flex items-center gap-1.5">
                          <span className="inline-block h-2 w-2 rounded-full" style={{ backgroundColor: categoryColor(txn.category) }} aria-hidden="true" />
                          {txn.category}
                        </span>
                        <span aria-hidden="true">·</span>
                        <span>{txn.txnType}</span>
                        <span aria-hidden="true">·</span>
                        <span>{txn.direction}</span>
                      </p>
                    </td>
                    <td>
                      {isEditing ? (
                        <Select
                          portal
                          aria-label="Edit category"
                          value={draftCategory}
                          onChange={setDraftCategory}
                          options={CATEGORIES.map((category) => ({
                            value: category,
                            label: category,
                          }))}
                        />
                      ) : (
                        <span className="inline-flex items-center gap-2 whitespace-nowrap text-sm">
                          <span className="inline-block h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: categoryColor(txn.category) }} aria-hidden="true" />
                          {txn.category}
                        </span>
                      )}
                    </td>
                    <td className="hidden lg:table-cell">
                      {isEditing ? (
                        <Select
                          portal
                          aria-label="Edit transaction type"
                          value={draftType}
                          onChange={setDraftType}
                          options={TXN_TYPES.map((type) => ({ value: type, label: type }))}
                        />
                      ) : <span className="whitespace-nowrap text-xs font-medium text-muted">{txn.txnType}</span>}
                    </td>
                    <td className="hidden text-xs font-semibold xl:table-cell">
                      <span className={txn.direction === "CREDIT" ? "chip chip-positive" : "chip chip-neutral"}>{txn.direction}</span>
                    </td>
                    <td className={`whitespace-nowrap font-semibold tabular-nums ${txn.direction === "CREDIT" ? "text-positive" : "text-ink"}`}>
                      {txn.direction === "CREDIT" ? "+" : "−"}{formatAmount(txn.amountPaise)}
                    </td>
                    <td className="hidden md:table-cell">
                      <div className="flex flex-wrap gap-1">
                        <span className={txn.isPrimary ? "chip chip-positive" : "chip chip-warning"}>
                          {txn.isPrimary ? "Primary" : "Duplicate"}
                        </span>
                        {!txn.countsInTotals && <span className="chip chip-neutral">Excluded</span>}
                        {txn.userCorrected && <span className="chip chip-accent">Corrected</span>}
                      </div>
                    </td>
                    <td className="whitespace-nowrap">
                      {isEditing ? (
                        <div className="flex gap-2">
                          <button type="button" disabled={saving} onClick={() => saveEdit(txn.id)} className="btn btn-primary px-2.5 py-1 text-xs">
                            {saving ? "Saving…" : "Save"}
                          </button>
                          <button type="button" disabled={saving} onClick={() => setEditingId(null)} className="btn btn-secondary px-2.5 py-1 text-xs">
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button type="button" onClick={() => startEdit(txn)} className="btn btn-secondary px-2.5 py-1 text-xs">
                          Edit
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
