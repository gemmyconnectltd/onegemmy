"use client";
import { ExportButton } from "@/components/ui/ExportButton";
import { ALL_TIME, periodFromQuery, periodRange } from "@/lib/period";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { fetchEvery } from "@/lib/exportTable";
import { expenseWorkspaceApi } from "@/lib/api/expenseWorkspace";
import { useEffect, useMemo, useState } from "react";
import { Menu } from "@base-ui/react/menu";
import { Check, Eye, MoreHorizontal, Pencil, Search, Trash2, Upload, X } from "lucide-react";
import { useExpenseWorkspace, useExpenseCategories, useExpenseAction, useBulkCreateExpenses } from "@/lib/api/hooks";
import type { ExpenseFilters } from "@/lib/api/expenseWorkspace";
import { Input, Select } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { TableScroll } from "@/components/ui/TableScroll";
import { StatusBadge } from "@/components/hr/State";
import { FinancialError, FinancialPagination } from "@/components/accounting/FinancialShared";
import { CashBalanceWarning } from "@/components/accounting/CashBalanceWarning";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { CsvImportDrawer, bulkOutcome } from "@/components/ui/CsvImportDrawer";
import { checkAmount, isIsoDate, type ImportIssue } from "@/lib/importValues";
import { BulkActionBar } from "@/components/ui/BulkActionBar";
import { useBulkSelection } from "@/lib/useBulkSelection";
import { ExpenseRules } from "./ExpenseRules";
import { EXPENSE_METHODS, ExpenseDenied, ExpenseHeader, useExpenseContext } from "./ExpenseShared";
import { useRouter } from "next/navigation";
import { toast } from "@/lib/feedback";
import { ExpenseEditor } from "./ExpenseEditor";
import { ExpenseDetails } from "./ExpenseDetails";
import { TableState } from "@/components/ui/TableState";
import { Refreshing } from "@/components/ui/LoadState";
import { isRefreshing } from "@/lib/loadState";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
interface ImportExpense { title: string; amount: number; expense_date: string; category: string; notes: string | null; }
function parseImport(raw: Record<string, string>) {
  const errors: ImportIssue[] = [];
  if (!raw.title?.trim()) errors.push({column: "title", message: "Description is required", summary: "missing Description"});
  const amount = checkAmount(raw.amount, "amount", "Amount");
  if ("issue" in amount) errors.push(amount.issue);
  else if (amount.value <= 0) errors.push({column: "amount", message: `Amount must be more than 0 (got '${raw.amount}')`, summary: "invalid Amount"});
  const date = raw.expensedate?.trim() ?? "";
  if (!date) errors.push({column: "expensedate", message: "Date is required", summary: "missing Date"});
  else if (!isIsoDate(date)) errors.push({column: "expensedate", message: `Date must be YYYY-MM-DD (got '${date}')`, summary: "invalid Date"});
  return { data: { title: raw.title?.trim() ?? "", amount: "value" in amount ? amount.value : 0, expense_date: date, category: raw.category?.trim() || "Other", notes: raw.notes?.trim() || null }, errors };
}
/** Paid is a separate fact from approved: on credit it is paid once the payment is recorded; paid now, once it is approved and posted. */
function PaymentState({ record }: { record: { status: string; on_credit?: boolean; paid_at?: string | null } }) {
  const [label, tone] = record.status === "Reversed" ? ["Reversed", "pesaa-badge-neutral"] : record.status === "Rejected" ? ["Not paid", "pesaa-badge-neutral"]
    : (record.on_credit ? !!record.paid_at : record.status === "Approved") ? ["Paid", "pesaa-badge-success"] : ["Unpaid", "pesaa-badge-warning"];
  return <span className={`pesaa-badge ${tone} mb-1 block w-fit`}>{label}</span>;
}

const MENU_ROW = "flex min-h-11 w-full cursor-pointer items-center gap-3 px-4 text-sm outline-none data-highlighted:bg-surface data-disabled:opacity-50";
/** The row's actions in one menu, the same as the Inventory lists: only what the expense's status and this person's permissions allow. */
function ExpenseActions({ reference, pending, decided, canUpdate, canDelete, busy, onView, onEdit, onApprove, onReject, onDelete }: {
  reference: string; pending: boolean; decided: boolean; canUpdate: boolean; canDelete: boolean; busy: boolean;
  onView: () => void; onEdit: () => void; onApprove: () => void; onReject: () => void; onDelete: () => void;
}) {
  return <Menu.Root modal={false}>
    <Menu.Trigger aria-label={`Actions for ${reference}`} onClick={e => e.stopPropagation()} className="flex h-11 w-11 items-center justify-center rounded-lg border border-border bg-card text-muted hover:text-accent focus-visible:outline-2 focus-visible:outline-accent data-popup-open:border-accent data-popup-open:text-accent"><MoreHorizontal size={20} /></Menu.Trigger>
    <Menu.Portal><Menu.Positioner align="end" sideOffset={6} className="z-50"><Menu.Popup className="w-56 max-w-[calc(100vw-2rem)] rounded-2xl border border-border bg-card py-2 text-foreground shadow-lg outline-none">
      <Menu.Item className={MENU_ROW} onClick={onView}><Eye size={18} />View details</Menu.Item>
      {pending && canUpdate && <Menu.Item className={MENU_ROW} onClick={onEdit}><Pencil size={18} />Edit</Menu.Item>}
      {pending && canUpdate && <><div className="my-2 border-t border-border" />
        <Menu.Item className={MENU_ROW} disabled={busy} onClick={onApprove}><Check size={18} />Approve</Menu.Item>
        <Menu.Item className={MENU_ROW} disabled={busy} onClick={onReject}><X size={18} />Reject</Menu.Item></>}
      {!decided && canDelete && <><div className="my-2 border-t border-border" /><Menu.Item className={`${MENU_ROW} text-red-600`} disabled={busy} onClick={onDelete}><Trash2 size={18} />Delete</Menu.Item></>}
    </Menu.Popup></Menu.Positioner></Menu.Portal>
  </Menu.Root>;
}

export function ExpenseList() { const { scope } = useExpenseContext(); return <List key={scope} />; }
function List() {
  const { scope, can, money } = useExpenseContext();
  const [filters, setFilters] = useState<ExpenseFilters>({});
  // Typing in the search waits until the person pauses; the other filters apply at once.
  const debouncedSearch = useDebouncedValue(filters.search);
  const deferred = useMemo(() => ({ ...filters, search: debouncedSearch }), [filters, debouncedSearch]);
  const [page, setPage] = useState(1);
  const query = useExpenseWorkspace(deferred, page, scope, can("read"));
  const categories = useExpenseCategories(1, deferred.category || "", scope, can("read"));
  const router = useRouter();
  const [editor, setEditor] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const action = useExpenseAction();
  const importExpenses = useBulkCreateExpenses();
  const { confirm, dialog } = useConfirmDialog();
  const records = query.data?.items ?? [];
  const bulk = useBulkSelection(records.filter(record => record.status !== "Approved").map(record => record.id));
  const filter = (patch: ExpenseFilters) => { setFilters(previous => ({...previous, ...patch})); setPage(1); };
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const id = params.get("record"), edit = params.get("edit");
    const linked = periodFromQuery(window.location.search);
    if (linked) queueMicrotask(() => setFilters(previous => ({ ...previous, from_date: linked.from, to_date: linked.to })));
    queueMicrotask(() => {
      if (edit && /^[0-9a-f-]{36}$/i.test(edit)) setEditor(edit);
      else if (params.get("create") === "1") setEditor("new");
      else if (id && /^[0-9a-f-]{36}$/i.test(id)) setSelected(id);
    });
  }, []);
  function act(id: string, operation: string) {
    const perform = () => { setError(null); action.mutate({ id, action: operation }, { onSuccess: () => { if (operation === "delete") setSelected(null); }, onError: setError }); };
    if (operation === "delete" || operation === "approve") confirm({ title: operation === "delete" ? "Delete expense?" : "Approve expense?", message: operation === "delete" ? "This removes the unapproved expense. This cannot be undone." : "This posts the expense and pays it from its recorded payment account. Review the amount, receipt and available balance first.", confirmLabel: operation === "delete" ? "Delete" : "Approve Expense", danger: operation === "delete", onConfirm: perform });
    else perform();
  }
  return <div className="min-w-0 space-y-4 md:space-y-5">{dialog}<ExpenseHeader title="Expenses" description="Record, review and approve business expenses." record onRecord={() => {setSelected(null); setEditor("new");}} /><ExpenseRules />
    {can("update") && <CashBalanceWarning />}
    <FinancialError error={error} />
    {!can("read") ? <ExpenseDenied /> : <section className="overflow-hidden rounded-xl border border-border bg-card">
      <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
        <div className="relative w-full sm:max-w-xs"><Search size={14} aria-hidden className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" /><Input aria-label="Search expenses" className="pl-9" value={filters.search || ""} onChange={e => filter({search: e.target.value})} placeholder="Description or reference" /></div>
        <Select aria-label="Category" className="w-full sm:w-44" value={filters.category || ""} onChange={e => filter({category: e.target.value})}><option value="">All categories</option>{categories.data?.items.map(category => <option key={category.id} value={category.name}>{category.name}</option>)}</Select>
        <Select aria-label="Payment method" className="w-full sm:w-40" value={filters.payment_method || ""} onChange={e => filter({payment_method: e.target.value})}><option value="">All methods</option>{EXPENSE_METHODS.map(method => <option key={method}>{method}</option>)}</Select>
        <Select aria-label="Approval status" className="w-full sm:w-40" value={filters.status || ""} onChange={e => filter({status: e.target.value})}><option value="">All statuses</option>{[["Pending", "Pending approval"], ["Approved", "Approved"], ["Rejected", "Rejected"], ["Reversed", "Reversed"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
        <PeriodFilter label="Date" value={filters.from_date || filters.to_date ? {key: "custom", from: filters.from_date || undefined, to: filters.to_date || undefined} : ALL_TIME}
          onChange={v => { const r = periodRange(v); filter({from_date: r.from || "", to_date: r.to || ""}); }} />
        {Object.values(filters).some(Boolean) && <Button variant="ghost" onClick={() => { setFilters({}); setPage(1); }}>Clear</Button>}
        <div className="flex items-center gap-2 sm:ml-auto">
        <ExportButton build={async () => {
          const items = await fetchEvery((p, s) => expenseWorkspaceApi.list(deferred, p, s), 100);
          return { filename: "expenses", headers: ["title", "amount", "expenseDate", "category", "notes"], rows: items.map((x) => [x.title, x.amount, x.expense_date, x.category, x.notes]) };
        }} />
        {can("create") && <Button variant="outline" onClick={() => setImporting(true)}><Upload size={14} />Import</Button>}
        </div>
      </div>
      {bulk.count > 0 && <div className="p-3"><BulkActionBar count={bulk.count} label="expense" onClear={bulk.clear} deleting={action.isPending} onDelete={() => confirm({title: "Delete selected expenses?", message: "Only unapproved expenses will be removed. This cannot be undone.", danger: true, confirmLabel: "Delete", onConfirm: async () => { setError(null); const results = await Promise.allSettled([...bulk.selected].map(id => action.mutateAsync({id, action: "delete"}))); if (results.some(result => result.status === "rejected")) setError({detail: "Some expenses could not be deleted. Refresh and review their status."}); bulk.clear(); }})} /></div>}
      {query.isLoading ? <TableState loading /> : query.error ? <div className="p-4"><FinancialError error={query.error} /><Button variant="outline" onClick={() => void query.refetch()}>Try again</Button></div> : <>
      <TableScroll><Refreshing busy={isRefreshing(query)}><table className="w-full min-w-[850px] text-left text-sm"><thead className="text-xs text-muted"><tr>{can("delete") && <th className="px-4 py-3"><input aria-label="Select unapproved expenses" type="checkbox" checked={bulk.allSelected} onChange={bulk.toggleAll} /></th>}{["Description", "Category", "Date", "Payment", "Amount", "Approval", "Actions"].map(label => <th key={label} className={`px-4 py-2.5 font-medium ${label === "Amount" || label === "Actions" ? "text-right" : ""}`}>{label}</th>)}</tr></thead><tbody className="divide-y divide-border">{records.map(record => <tr key={record.id} className="hover:bg-surface/50">{can("delete") && <td className="px-4 py-3"><input aria-label={`Select ${record.reference}`} type="checkbox" disabled={record.status === "Approved"} checked={bulk.selected.has(record.id)} onChange={() => bulk.toggle(record.id)} /></td>}<td className="max-w-56 px-4 py-3"><button onClick={() => setSelected(record.id)} className="block max-w-full truncate text-left font-semibold hover:text-accent">{record.title}</button><span className="mt-1 block text-[10px] text-muted">{record.reference}</span></td><td className="px-4 py-3 text-muted">{record.category}</td><td className="whitespace-nowrap px-4 py-3 text-muted">{record.expense_date}</td><td className="px-4 py-3 text-muted"><PaymentState record={record} />{record.on_credit ? "Pay later" : record.payment_method}</td><td className="whitespace-nowrap px-4 py-3 text-right font-semibold tabular-nums">{money(record.amount, record.currency_code || undefined)}</td><td className="px-4 py-3"><StatusBadge status={record.status} /></td><td className="px-4 py-3 text-right"><ExpenseActions reference={record.reference} pending={record.status === "Pending"} decided={record.status === "Approved"}
          canUpdate={can("update")} canDelete={can("delete")} busy={action.isPending} onView={() => setSelected(record.id)} onEdit={() => setEditor(record.id)}
          onApprove={() => act(record.id, "approve")} onReject={() => act(record.id, "reject")} onDelete={() => act(record.id, "delete")} /></td></tr>)}</tbody></table></Refreshing></TableScroll>
      {!records.length && <div className="p-10 text-center"><p className="text-sm font-semibold">No expenses found</p><p className="mt-1 text-xs text-muted">Record an expense or adjust your filters.</p></div>}
      <div className="px-4 pb-2"><FinancialPagination page={page} total={query.data?.total || 0} size={25} onPage={setPage} /></div></>}
    </section>}
    {editor && <ExpenseEditor key={editor} id={editor === "new" ? null : editor} onClose={() => {setEditor(null); router.replace("/expenses/list", {scroll: false});}} onSaved={() => {const editing = editor !== "new"; setEditor(null); router.replace("/expenses/list", {scroll: false}); toast(editing ? "Expense updated" : "Expense recorded");}} />}
    {selected && <ExpenseDetails key={selected} id={selected} onEdit={() => {setEditor(selected); setSelected(null);}} onClose={() => setSelected(null)} onAction={act} busy={action.isPending} />}
    <CsvImportDrawer<ImportExpense> open={importing} onClose={() => setImporting(false)} onSubmit={async items => bulkOutcome("expense", (await importExpenses.mutateAsync(items)).data)} module="expenses" templateNumberColumns={["amount"]} effects={items => [`Creates ${items.length.toLocaleString()} expense${items.length === 1 ? "" : "s"} as Pending. Nothing is posted to the accounts until each one is approved.`]} title="Import Expenses" itemNoun="expense" templateFilename="expenses_template.xlsx" templateHeaders={["title", "amount", "expenseDate", "category", "notes"]} templateSampleRows={[["Rent", "150000", "2026-10-01", "Rent", "Monthly rent"]]} previewColumns={[{key: "title", label: "Description", required: true}, {key: "amount", label: "Amount", required: true}, {key: "expensedate", label: "Date", required: true}, {key: "category", label: "Category"}, {key: "notes", label: "Notes"}]} parseRow={parseImport} />
  </div>;
}
