"use client";
import { apiErrorMessage, fieldErrorsOf } from "@/lib/api/errors";
import { StatCard } from "@/components/ui/StatCard";
import { ExportButton } from "@/components/ui/ExportButton";
import { fetchEvery } from "@/lib/exportTable";
import { salesApi } from "@/lib/api/sales";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";
import { useAuth } from "@/lib/auth";
import { TableScroll } from "@/components/ui/TableScroll";

import { orderBaseOutstanding, orderBasePaid, orderBaseTotal } from "@/lib/baseMoney";
import { fmtMoney } from "@/lib/config";
import { fmtDateTime } from "@/lib/date";
import { useAppConfig } from "@/lib/appConfig";
import Link from "next/link";
import { useState, useMemo } from "react";
import {
  Users, Plus, Search, Phone, Mail, MapPin, TrendingUp, Star,
  Edit2, Trash2, AlertCircle, ShoppingCart, CheckCircle2,
  UserX, Building2, Upload,
} from "lucide-react";
import { useCustomers, useOrders, useCreateCustomer, useUpdateCustomer, useDeleteCustomer, useBulkCreateCustomers } from "@/lib/api/hooks";
import type { ApiCustomer, ApiOrder } from "@/lib/api/sales";
import { CardFields, EMPTY_CARD, cardBody, cardProblems, type CardValues } from "@/components/insurance/CardForm";
import { CustomerInsurancePanel } from "@/components/insurance/CustomerInsurance";
import { Toggle } from "@/components/ui/Toggle";
import { useInsuranceOn } from "@/lib/insurance";
import { PaymentStatusBadge } from "@/components/accounting/InvoiceDocument";
import { RecordPaymentDrawer } from "@/components/accounting/RecordPaymentDrawer";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, FormRow, FormSection, MoneyField } from "@/components/ui/FormKit";
import { Button } from "@/components/ui/Button";
import { BulkActionBar } from "@/components/ui/BulkActionBar";
import { useBulkSelection } from "@/lib/useBulkSelection";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { CsvImportDrawer, bulkOutcome } from "@/components/ui/CsvImportDrawer";
import type { ImportIssue } from "@/lib/importValues";
import { Pagination } from "@/components/ui/Pagination";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { TableState } from "@/components/ui/TableState";
import { Refreshing } from "@/components/ui/LoadState";
import { isRefreshing } from "@/lib/loadState";
import { useWholesaleEnabled } from "@/lib/wholesale";

const CUSTOMER_CSV_HEADERS = ["name", "email", "phone", "address", "customerType"];

interface CustomerImportRow {
  name: string;
  email: string | null;
  phone: string | null;
  address: string | null;
  customer_type: string;
  is_active: true;
}

function parseCustomerRow(raw: Record<string, string>): { data: CustomerImportRow; errors: ImportIssue[] } {
  const errors: ImportIssue[] = [];
  const name = raw.name?.trim() ?? "", email = raw.email?.trim() ?? "", phone = raw.phone?.trim() ?? "";
  if (!name) errors.push({ column: "name", message: "Name is required", summary: "missing Name" });
  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) errors.push({ column: "email", message: `Email '${email}' isn't a valid address`, summary: "invalid Email" });
  const digits = phone.replace(/\D/g, "");
  if (phone && (digits.length < 7 || digits.length > 15 || /[a-z]/i.test(phone))) errors.push({ column: "phone", message: `Phone '${phone}' isn't a phone number`, summary: "invalid Phone" });
  const customerType = (raw.customertype || "individual").trim().toLowerCase();
  if (!TYPE_OPTS.includes(customerType)) errors.push({ column: "customertype", message: `Type must be one of ${TYPE_OPTS.join(", ")} (got '${raw.customertype}')`, summary: "invalid Type" });
  return {
    data: {
      name,
      email: email || null,
      phone: phone || null,
      address: raw.address?.trim() || null,
      customer_type: TYPE_OPTS.includes(customerType) ? customerType : "individual",
      is_active: true,
    },
    errors,
  };
}

const TYPE_OPTS = ["individual", "business", "vip", "wholesale", "distributor", "reseller"];  // wholesale, distributor and reseller may buy at wholesale prices

const EMPTY_FORM = {
  name: "", email: "", phone: "", address: "", tin: "",
  customer_type: "individual", is_active: true, credit_daily_limit: "",
};
type FormState = typeof EMPTY_FORM;

function initials(name: string) {
  return name.split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase();
}

function typeBadge(type: string) {
  const map: Record<string, string> = {
    individual: "bg-blue-100 text-blue-700",
    business:   "bg-purple-100 text-purple-700",
    vip:        "bg-amber-100 text-amber-700",
    wholesale:  "bg-emerald-100 text-emerald-700",
  };
  return map[type] ?? "bg-surface text-muted";
}

export default function CustomersPage() {
  const { hasPermission } = useAuth();
  const insuranceOn = useInsuranceOn();
  // Off for every new customer: most pay 100% themselves, and only the ones with a card need these fields.
  const [hasInsurance, setHasInsurance] = useState(false);
  const [card, setCard] = useState<CardValues>(EMPTY_CARD);
  const wholesaleOn = useWholesaleEnabled();  // the Wholesale customer type only where Pesaa switched wholesale on
  const { currency, currencySymbol, brandColor } = useAppConfig();
  const COLOR = brandColor;
  const fmt = (v: number) => fmtMoney(v, currencySymbol);

  const [error, setError] = useState<string | null>(null);
  const [shownLoadError, setShownLoadError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search);
  const [typeFilter, setTypeFilter] = useState("All");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [showAdd, setShowAdd] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [editing, setEditing] = useState<ApiCustomer | null>(null);
  const [viewing, setViewing] = useState<ApiCustomer | null>(null);
  const [recordingPaymentFor, setRecordingPaymentFor] = useState<ApiOrder | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [formFailure, setFormFailure] = useState<unknown>(null);  // the server's answer: summary plus a message on each field

  // Reset to page 1 right where a filter changes, not via an effect.
  const onSearchChange = (v: string) => { setSearch(v); setPage(1); };
  const onTypeFilterChange = (t: string) => { setTypeFilter(t); setPage(1); };
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const range = periodRange(period);
  const onPeriodChange = (v: PeriodValue) => { setPeriod(v); setPage(1); };

  const customersQ = useCustomers(page, pageSize, debouncedSearch || undefined, typeFilter === "All" ? undefined : typeFilter, undefined, range);
  // Order history feeds the revenue/top-spender stats and each row's per-customer
  // totals; it's independent of which page of customers is showing.
  const ordersQ = useOrders(1, 500);
  const loading = customersQ.isLoading || ordersQ.isLoading;
  const listFailed = customersQ.isError && !customersQ.data;  // shown in place of the list, with a retry — never as "no records"
  const customers = useMemo(() => customersQ.data?.items ?? [], [customersQ.data]);
  const total = customersQ.data?.total ?? 0;
  const orders = useMemo(() => ordersQ.data?.items ?? [], [ordersQ.data]);

  const loadError = customersQ.error ?? ordersQ.error;
  const loadErrorMessage = loadError ? apiErrorMessage(loadError, "Failed to load customers") : null;
  if (loadErrorMessage !== shownLoadError) {
    setShownLoadError(loadErrorMessage);
    if (loadErrorMessage !== null) setError(loadErrorMessage);
  }

  const createCustomer = useCreateCustomer();
  const updateCustomer = useUpdateCustomer();
  const deleteCustomer = useDeleteCustomer();
  const bulkCreateCustomers = useBulkCreateCustomers();
  const saving = createCustomer.isPending || updateCustomer.isPending;

  // orders grouped by customer_id — used for each visible row's order count/spend
  const ordersByCustomer = useMemo(() => {
    const map: Record<string, ApiOrder[]> = {};
    for (const o of orders) {
      if (o.customer_id) {
        if (!map[o.customer_id]) map[o.customer_id] = [];
        map[o.customer_id].push(o);
      }
    }
    return map;
  }, [orders]);

  const totalSpent = (id: string) =>
    (ordersByCustomer[id] ?? []).filter((o) => o.status === "Completed").reduce((s, o) => s + orderBaseTotal(o), 0);

  const lastOrder = (id: string) => {
    const os = (ordersByCustomer[id] ?? []).sort((a, b) =>
      new Date(b.ordered_at ?? 0).getTime() - new Date(a.ordered_at ?? 0).getTime()
    );
    return os[0]?.ordered_at ?? null;
  };

  // stats — computed from order history directly (not the current customers
  // page) so they stay correct regardless of which page/filter is showing.
  const completedOrders = useMemo(() => orders.filter((o) => o.status === "Completed"), [orders]);
  const totalRevenue = completedOrders.reduce((s, o) => s + orderBaseTotal(o), 0);
  const topSpender = useMemo(() => {
    const totals = new Map<string, { name: string; total: number }>();
    for (const o of completedOrders) {
      if (!o.customer_id) continue;
      const entry = totals.get(o.customer_id) ?? { name: o.customer?.name ?? "—", total: 0 };
      entry.total += o.total;
      totals.set(o.customer_id, entry);
    }
    return [...totals.values()].sort((a, b) => b.total - a.total)[0];
  }, [completedOrders]);

  const stats = [
    { label: "Total Customers", value: String(total),             icon: Users,       color: COLOR },
    { label: "Total Revenue",   value: fmt(totalRevenue),         icon: TrendingUp,  color: "#0284c7" },
    { label: "Top Spender",     value: topSpender ? topSpender.name.split(" ")[0] : "—", icon: Star, color: "#b45309" },
  ];

  const bulk = useBulkSelection(customers.map((c) => c.id));
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const [bulkDeleting, setBulkDeleting] = useState(false);

  function confirmBulkDelete() {
    confirm({
      title: "Delete Customers",
      message: `Delete ${bulk.count} selected customer${bulk.count === 1 ? "" : "s"}? This cannot be undone.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: async () => {
        setBulkDeleting(true);
        await Promise.allSettled(Array.from(bulk.selected).map((id) => deleteCustomer.mutateAsync(id)));
        setBulkDeleting(false);
        bulk.clear();
      },
    });
  }

  // form helpers
  const openAdd = () => { setForm(EMPTY_FORM); setHasInsurance(false); setCard(EMPTY_CARD); setFormError(null); setFormFailure(null); setShowAdd(true); };
  const openEdit = (c: ApiCustomer) => {
    setEditing(c);
    setForm({ name: c.name, email: c.email ?? "", phone: c.phone ?? "", address: c.address ?? "", tin: c.tin ?? "", customer_type: c.customer_type, is_active: c.is_active, credit_daily_limit: c.credit_daily_limit == null ? "" : String(c.credit_daily_limit) });
    setFormError(null);
  };
  const closeDrawer = () => { setShowAdd(false); setEditing(null); setFormFailure(null); };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!form.name.trim()) return;
    // Every new customer, individual or business, needs a TIN (older customers without one can be saved until it is added).
    if (!form.tin.trim() && (!editing || editing.tin)) { setFormError("Enter the customer's TIN. It appears on their receipts and invoices."); return; }
    const withCard = insuranceOn && !editing && hasInsurance;
    const cardMissing = withCard ? (Object.values(cardProblems(card))[0] ?? null) : null;
    if (cardMissing) { setFormError(cardMissing); return; }
    const payload = {
      name: form.name.trim(),
      email: form.email.trim() || null,
      phone: form.phone.trim() || null,
      address: form.address.trim() || null,
      ...(form.tin.trim() ? { tin: form.tin.trim() } : {}),
      ...(hasPermission("credit:approve") ? { credit_daily_limit: form.credit_daily_limit.trim() === "" ? null : form.credit_daily_limit } : {}),
      ...(withCard ? { insurance: cardBody(card) } : {}),
      customer_type: form.customer_type,
      is_active: form.is_active,
    };
    setFormFailure(null);
    const onError = (err: Error) => setFormFailure(err);
    const onSuccess = () => { setError(null); closeDrawer(); };
    if (editing) {
      updateCustomer.mutate({ id: editing.id, data: payload }, { onSuccess, onError });
    } else {
      createCustomer.mutate(payload, { onSuccess, onError });
    }
  };

  const handleDelete = (id: string) => {
    confirm({
      title: "Delete Customer",
      message: "Delete this customer? This cannot be undone.",
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => {
        return deleteCustomer.mutateAsync(id, {
          onSuccess: () => { if (viewing?.id === id) setViewing(null); },
          onError: (err: Error) => setError(apiErrorMessage(err, "Failed to delete customer")),
        });
      },
    });
  };

  const viewingOrders = viewing ? (ordersByCustomer[viewing.id] ?? []).sort((a, b) =>
    new Date(b.ordered_at ?? 0).getTime() - new Date(a.ordered_at ?? 0).getTime()
  ) : [];

  // Account summary — derived straight from each Completed order's
  // amount_paid/outstanding_balance/is_overdue, the same numbers Sales and
  // Accounting read, so this can never disagree with them.
  const viewingCompletedOrders = viewingOrders.filter((o) => o.status === "Completed");
  const accountSummary = {
    totalInvoiced: viewingCompletedOrders.reduce((s, o) => s + orderBaseTotal(o), 0),
    totalPaid: viewingCompletedOrders.reduce((s, o) => s + orderBasePaid(o), 0),
    outstanding: viewingCompletedOrders.reduce((s, o) => s + orderBaseOutstanding(o), 0),
    overdue: viewingCompletedOrders.filter((o) => o.is_overdue).reduce((s, o) => s + orderBaseOutstanding(o), 0),
  };

  // Chronological statement — one Invoice line per completed order and one
  // Payment line per completed (non-reversed) payment against it, sorted by
  // date with a running balance. Built from the same order/payment rows as
  // everywhere else, never a separately-tracked debt figure.
  type StatementEntry = { date: string; reference: string; type: "Invoice" | "Payment"; debit: number; credit: number };
  const statementEntries: StatementEntry[] = viewingCompletedOrders.flatMap((o) => [
    { date: o.ordered_at ?? o.created_at ?? "", reference: o.order_number, type: "Invoice" as const, debit: o.total, credit: 0 },
    ...o.payments.filter((p) => p.status === "Completed").map((p) => (
      { date: p.paid_at, reference: p.reference, type: "Payment" as const, debit: 0, credit: p.amount }
    )),
  ]).sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime());
  const statementLines = statementEntries.reduce<(StatementEntry & { balance: number })[]>((acc, e) => {
    const prevBalance = acc.length > 0 ? acc[acc.length - 1].balance : 0;
    acc.push({ ...e, balance: prevBalance + e.debit - e.credit });
    return acc;
  }, []);

  return (
    <div className="space-y-6">
      {confirmDialog}
      {/* Header */}
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">Customers</h1>
          <p className="text-sm text-muted mt-0.5">{loading ? "Loading..." : `${total} total customer${total === 1 ? "" : "s"}`}</p>
        </div>
        <div className="flex items-center gap-2">
          <ExportButton build={async () => {
            const items = await fetchEvery((p, s) => salesApi.listCustomers(p, s, debouncedSearch || undefined, typeFilter === "All" ? undefined : typeFilter, range), 500);
            return { filename: "customers", headers: CUSTOMER_CSV_HEADERS, rows: items.map((c) => [c.name, c.email, c.phone, c.address, c.customer_type]) };
          }} />
          <Button variant="secondary" onClick={() => setShowImport(true)}><Upload size={15} /> Import</Button>
          <Button color={COLOR} onClick={openAdd}><Plus size={15} /> Add Customer</Button>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
          <AlertCircle size={15} /> {error}
          <button className="ml-auto text-xs underline" onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      {/* Stats */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {stats.map((s) => <StatCard key={s.label} label={s.label} value={s.value} icon={s.icon} color={s.color} loading={loading} />)}
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2 bg-card border border-border rounded-xl px-3 py-2 w-64 focus-within:border-foreground/20 transition-colors pesaa-responsive-toolbar">
          <Search size={14} className="text-muted flex-shrink-0" />
          <input value={search} onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search name, phone, email..."
            className="flex-1 text-[13px] outline-none bg-transparent text-foreground placeholder:text-muted" />
        </div>
        <div className="flex items-center gap-1 bg-surface border border-border rounded-xl p-1">
          {["All", ...TYPE_OPTS.filter((t) => wholesaleOn || t !== "wholesale")].map((t) => (
            <button key={t} onClick={() => onTypeFilterChange(t)}
              className={`px-3 py-1.5 text-[12px] font-semibold rounded-lg transition-colors capitalize ${typeFilter === t ? "text-white" : "text-foreground/50 hover:text-foreground"}`}
              style={typeFilter === t ? { backgroundColor: COLOR } : undefined}>
              {t}
            </button>
          ))}
        </div>
        <PeriodFilter value={period} onChange={onPeriodChange} label="Added" />
      </div>

      {/* Table */}
      {loading || listFailed ? (
        <TableState loading={loading} error={listFailed ? customersQ.error : undefined} onRetry={() => void customersQ.refetch()} />
      ) : customers.length === 0 ? (
        <div className="py-20 text-center bg-card border border-border rounded-xl">
          <Users size={32} className="text-border mx-auto mb-3" />
          <p className="text-sm font-semibold text-muted">No customers found</p>
          <p className="text-xs text-muted mt-1 mb-4">Add your first customer to start tracking purchases</p>
          <Button color={COLOR} size="sm" onClick={openAdd}><Plus size={13} /> Add Customer</Button>
        </div>
      ) : (
        <div className="space-y-3">
          {bulk.count > 0 && (
            <BulkActionBar count={bulk.count} label="customer" onDelete={confirmBulkDelete} onClear={bulk.clear} deleting={bulkDeleting} />
          )}
        <div className="space-y-3 md:hidden" aria-label="Customer cards">
          <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={bulk.allSelected} ref={(el) => { if (el) el.indeterminate = bulk.someSelected; }} onChange={bulk.toggleAll} />Select this page</label>
          {customers.map((c) => <article key={c.id} className="min-w-0 rounded-xl border border-border bg-card p-4"><div className="flex items-start justify-between gap-3"><div className="min-w-0"><button className="text-left text-sm font-semibold text-accent" onClick={() => setViewing(c)}>{c.name}</button><p className="break-all text-sm text-muted">{c.email || c.phone || "No contact details"}</p><p className="text-xs capitalize text-muted">{c.customer_type} · {c.is_active ? "Active" : "Inactive"}</p></div><label className="flex h-11 w-11 shrink-0 items-center justify-center"><input type="checkbox" aria-label={`Select ${c.name}`} checked={bulk.selected.has(c.id)} onChange={() => bulk.toggle(c.id)} /></label></div><dl className="my-3 grid grid-cols-2 gap-3 text-sm"><div><dt className="text-xs text-muted">Orders</dt><dd>{(ordersByCustomer[c.id] ?? []).length}</dd></div><div><dt className="text-xs text-muted">Total spent</dt><dd>{fmt(totalSpent(c.id))}</dd></div></dl><div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => setViewing(c)}>View</Button><Button variant="outline" onClick={() => openEdit(c)}>Edit</Button><Button variant="destructive" onClick={() => handleDelete(c.id)}>Delete</Button></div></article>)}
        </div>
        <div className="hidden md:block bg-card border border-border rounded-xl overflow-hidden"><Refreshing busy={isRefreshing(customersQ)} className="overflow-x-auto">
          <TableScroll><table className="w-full min-w-160">
            <thead>
              <tr className="border-b border-border text-left">
                <th className="px-4 py-3 w-10">
                  <input type="checkbox" checked={bulk.allSelected} ref={(el) => { if (el) el.indeterminate = bulk.someSelected; }} onChange={bulk.toggleAll} className="w-4 h-4 rounded" />
                </th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Customer</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Contact</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Type</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Orders</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Last Order</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide text-right">Total Spent</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Status</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {customers.map((c) => {
                const spent = totalSpent(c.id);
                const orderCount = (ordersByCustomer[c.id] ?? []).length;
                const last = lastOrder(c.id);
                return (
                  <tr key={c.id} className="hover:bg-surface/50 transition-colors group cursor-pointer"
                    onClick={() => setViewing(c)}>
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" checked={bulk.selected.has(c.id)} onChange={() => bulk.toggle(c.id)} className="w-4 h-4 rounded" />
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        <div className="w-8 h-8 rounded-full flex items-center justify-center text-[11px] font-bold text-white flex-shrink-0"
                          style={{ backgroundColor: COLOR }}>
                          {initials(c.name)}
                        </div>
                        <Link href={`/customers/${c.id}`} className="text-sm font-semibold text-foreground hover:text-accent hover:underline focus-visible:outline-2 focus-visible:outline-accent">{c.name}</Link>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="space-y-0.5">
                        {c.phone && <div className="flex items-center gap-1.5 text-[12px] text-muted"><Phone size={11} /> {c.phone}</div>}
                        {c.email && <div className="flex items-center gap-1.5 text-[12px] text-muted"><Mail size={11} /> {c.email}</div>}
                        {c.tin && <div className="text-[12px] text-muted">TIN: <span className="font-medium text-foreground">{c.tin}</span></div>}
                        {!c.phone && !c.email && <span className="text-[12px] text-muted">—</span>}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <span className={`text-[11px] font-semibold px-2.5 py-1 rounded-full capitalize ${typeBadge(c.customer_type)}`}>
                        {c.customer_type}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-sm text-muted tabular-nums">{orderCount}</td>
                    <td className="px-4 py-3 text-sm text-muted whitespace-nowrap">{last ? fmtDateTime(last) : "—"}</td>
                    <td className="px-4 py-3 text-right text-sm font-bold text-foreground tabular-nums font-mono">
                      {spent > 0 ? fmt(spent) : "—"}
                    </td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full ${c.is_active ? "bg-emerald-100 text-emerald-700" : "bg-red-100 text-red-600"}`}>
                        {c.is_active ? <CheckCircle2 size={10} /> : <UserX size={10} />}
                        {c.is_active ? "Active" : "Inactive"}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-1.5"
                        onClick={(e) => e.stopPropagation()}>
                        <button onClick={() => openEdit(c)} aria-label="Edit customer"
                          className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-accent hover:bg-accent/10 transition-colors text-[12px] font-semibold disabled:opacity-50">
                          <Edit2 size={13} /> Edit
                        </button>
                        <button onClick={() => handleDelete(c.id)} aria-label="Delete customer"
                          className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 transition-colors text-[12px] font-semibold disabled:opacity-50">
                          <Trash2 size={13} /> Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table></TableScroll></Refreshing>
          <Pagination page={page} pageSize={pageSize} total={total} onPageChange={setPage} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="customers" color={COLOR} />
        </div>
        </div>
      )}

      {/* View Drawer */}
      <Drawer open={!!viewing} onClose={() => setViewing(null)}
        title={viewing?.name ?? ""} description={viewing?.customer_type} size="md">
        {viewing && (
          <div className="p-5 space-y-5">
            {/* info */}
            <div className="bg-surface rounded-xl p-4 space-y-3">
              {[
                { icon: Phone,    label: "Phone",   value: viewing.phone ?? "—" },
                { icon: Mail,     label: "Email",   value: viewing.email ?? "—" },
                { icon: MapPin,   label: "Address", value: viewing.address ?? "—" },
                { icon: Building2,label: "Type",    value: viewing.customer_type },
              ].map(({ icon: Icon, label, value }) => (
                <div key={label} className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-[12px] text-muted">
                    <Icon size={13} /> {label}
                  </div>
                  <span className="text-[13px] font-semibold text-foreground capitalize">{value}</span>
                </div>
              ))}
            </div>

            <CustomerInsurancePanel key={viewing.id} customerId={viewing.id} customerName={viewing.name} />

            {/* spend summary */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="bg-surface rounded-xl p-3 text-center">
                <p className="text-lg font-extrabold text-foreground truncate">{viewingOrders.length}</p>
                <p className="text-[11px] text-muted mt-0.5">Total Orders</p>
              </div>
              <div className="bg-surface rounded-xl p-3 text-center">
                <p className="text-lg font-extrabold text-foreground font-mono truncate" title={fmt(totalSpent(viewing.id))}>{fmt(totalSpent(viewing.id))}</p>
                <p className="text-[11px] text-muted mt-0.5">Total Spent</p>
              </div>
            </div>

            {/* Customer Account — real outstanding balance, derived from
                the same amount_paid/outstanding_balance every other screen
                reads, never a separately-maintained debt number. */}
            {accountSummary.totalInvoiced > 0 && (
              <div>
                <p className="text-[11px] font-bold text-muted uppercase tracking-wider mb-3">Customer Account</p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="bg-surface rounded-xl p-3 text-center">
                    <p className="text-lg font-extrabold text-foreground font-mono truncate" title={fmt(accountSummary.totalInvoiced)}>{fmt(accountSummary.totalInvoiced)}</p>
                    <p className="text-[11px] text-muted mt-0.5">Total Invoiced</p>
                  </div>
                  <div className="bg-surface rounded-xl p-3 text-center">
                    <p className="text-lg font-extrabold text-emerald-600 font-mono truncate" title={fmt(accountSummary.totalPaid)}>{fmt(accountSummary.totalPaid)}</p>
                    <p className="text-[11px] text-muted mt-0.5">Total Paid</p>
                  </div>
                  <div className="bg-surface rounded-xl p-3 text-center">
                    <p className={`text-lg font-extrabold font-mono truncate ${accountSummary.outstanding > 0 ? "text-amber-600" : "text-foreground"}`} title={fmt(accountSummary.outstanding)}>{fmt(accountSummary.outstanding)}</p>
                    <p className="text-[11px] text-muted mt-0.5">Outstanding Balance</p>
                  </div>
                  <div className="bg-surface rounded-xl p-3 text-center">
                    <p className={`text-lg font-extrabold font-mono truncate ${accountSummary.overdue > 0 ? "text-red-600" : "text-foreground"}`} title={fmt(accountSummary.overdue)}>{fmt(accountSummary.overdue)}</p>
                    <p className="text-[11px] text-muted mt-0.5">Overdue</p>
                  </div>
                </div>
              </div>
            )}

            {/* Outstanding invoices — quick access to Record Payment per invoice */}
            {viewingCompletedOrders.some((o) => o.outstanding_balance > 0) && (
              <div>
                <p className="text-[11px] font-bold text-muted uppercase tracking-wider mb-3">Outstanding Invoices</p>
                <div className="space-y-2">
                  {viewingCompletedOrders.filter((o) => o.outstanding_balance > 0).map((o) => (
                    <div key={o.id} className="flex items-center justify-between bg-surface rounded-xl px-3 py-2.5">
                      <div className="min-w-0">
                        <p className="text-[13px] font-semibold text-foreground">{o.order_number}</p>
                        <div className="mt-1"><PaymentStatusBadge paymentStatus={o.payment_status} isOverdue={o.is_overdue} /></div>
                      </div>
                      <div className="text-right flex-shrink-0 flex items-center gap-2">
                        <span className="text-[13px] font-bold text-amber-600 tabular-nums font-mono">{fmt(o.outstanding_balance)}</span>
                        {hasPermission("accounts_receivable:create") && <Button size="sm" color={COLOR} onClick={() => setRecordingPaymentFor(o)}>Record</Button>}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Customer Statement — chronological, derived from real invoice/payment rows */}
            {statementLines.length > 0 && (
              <div>
                <p className="text-[11px] font-bold text-muted uppercase tracking-wider mb-3">Statement</p>
                <div className="border border-border rounded-xl overflow-hidden">
                  <TableScroll><table className="w-full text-[12px]">
                    <thead>
                      <tr className="bg-surface text-left text-muted">
                        <th className="px-3 py-2 font-semibold">Date</th>
                        <th className="px-3 py-2 font-semibold">Reference</th>
                        <th className="px-3 py-2 font-semibold text-right">Debit</th>
                        <th className="px-3 py-2 font-semibold text-right">Credit</th>
                        <th className="px-3 py-2 font-semibold text-right">Balance</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {statementLines.map((line, i) => (
                        <tr key={i}>
                          <td className="px-3 py-2 text-muted whitespace-nowrap">{new Date(line.date).toLocaleDateString()}</td>
                          <td className="px-3 py-2 font-medium text-foreground font-mono">{line.reference}</td>
                          <td className="px-3 py-2 text-right tabular-nums text-foreground">{line.debit > 0 ? fmt(line.debit) : ""}</td>
                          <td className="px-3 py-2 text-right tabular-nums text-emerald-600">{line.credit > 0 ? fmt(line.credit) : ""}</td>
                          <td className="px-3 py-2 text-right tabular-nums font-semibold text-foreground">{fmt(line.balance)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table></TableScroll>
                </div>
              </div>
            )}

            {/* order history */}
            {viewingOrders.length > 0 && (
              <div>
                <p className="text-[11px] font-bold text-muted uppercase tracking-wider mb-3 flex items-center gap-2">
                  <ShoppingCart size={12} /> Order History
                </p>
                <div className="space-y-2 max-h-64 overflow-y-auto">
                  {viewingOrders.map((o) => (
                    <div key={o.id} className="flex items-center justify-between bg-surface rounded-xl px-3 py-2.5">
                      <div>
                        <p className="text-[13px] font-semibold text-foreground">{o.order_number}</p>
                        <p className="text-[11px] text-muted">{fmtDateTime(o.ordered_at)} · {o.items.length} item{o.items.length !== 1 ? "s" : ""}</p>
                      </div>
                      <div className="text-right">
                        <p className="text-[13px] font-bold text-foreground tabular-nums font-mono">{fmt(o.total)}</p>
                        <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded-full ${o.status === "Completed" ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-700"}`}>
                          {o.status}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* actions */}
            <div className="flex gap-2 pt-1">
              <Button color={COLOR} size="sm" onClick={() => { setViewing(null); openEdit(viewing); }}>
                <Edit2 size={13} /> Edit
              </Button>
              <Button variant="danger" size="sm" onClick={() => handleDelete(viewing.id)}>
                <Trash2 size={13} /> Delete
              </Button>
            </div>
          </div>
        )}
      </Drawer>

      {/* Add / Edit Drawer */}
      <Drawer open={showAdd || !!editing} onClose={closeDrawer}
        title={editing ? "Edit Customer" : "New Customer"}
        description={editing ? editing.name : "Add a customer to track their orders and spending"}
        size="md">
        <form onSubmit={handleSubmit} className="space-y-5 p-4 sm:p-5">
          <FormErrorSummary errors={formError} error={formFailure} />
          <FieldErrors errors={fieldErrorsOf(formFailure)}>
          <FormSection variant="plain" title="Basic information">
            <FormRow><Field label="Full name" required name="name">
              <Input autoFocus required value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} placeholder="e.g. Jean Pierre" />
            </Field></FormRow>
            <Field label="Customer type">
              <Select value={form.customer_type} onChange={(e) => setForm((f) => ({ ...f, customer_type: e.target.value }))}>
                {TYPE_OPTS.filter((t) => wholesaleOn || t !== "wholesale" || form.customer_type === t).map((t) => <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>)}
              </Select>
            </Field>
            <Field label="Status">
              <Select value={form.is_active ? "active" : "inactive"} onChange={(e) => setForm((f) => ({ ...f, is_active: e.target.value === "active" }))}>
                <option value="active">Active</option><option value="inactive">Inactive</option>
              </Select>
            </Field>
          </FormSection>
          <FormSection variant="plain" title="Contact details">
            <Field label="Phone" name="phone"><Input type="tel" value={form.phone} onChange={(e) => setForm((f) => ({ ...f, phone: e.target.value }))} placeholder="+250 788 123 456" /></Field>
            <Field label="Email" name="email"><Input type="email" value={form.email} onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))} placeholder="jean@example.com" /></Field>
            <FormRow><Field label="Address" name="address"><Input value={form.address} onChange={(e) => setForm((f) => ({ ...f, address: e.target.value }))} placeholder="Street, City" /></Field></FormRow>
          </FormSection>
          <FormSection variant="plain" title="Tax and credit">
            <Field label="TIN" required name="tin" hint="Tax identification number, for individuals and businesses."><Input value={form.tin} maxLength={50} inputMode="numeric" onChange={(e) => setForm({ ...form, tin: e.target.value })} placeholder="e.g. 100200300" /></Field>
            {hasPermission("credit:approve") && <MoneyField id="credit_daily_limit" label="Daily credit limit" aria-label="Customer daily credit limit" currency={currency} value={form.credit_daily_limit} onChange={(value) => setForm((f) => ({ ...f, credit_daily_limit: value }))} hint="Empty uses the business default. Zero requires approval for any credit." />}
          </FormSection>
          {insuranceOn && !editing && <div className="space-y-3 rounded-xl border border-border p-3">
            <div className="flex items-center justify-between gap-3">
              <div><p className="text-[13px] font-semibold">Has insurance</p><p className="text-xs text-muted">{hasInsurance ? "Their insurer pays part of covered purchases." : "Leave off for customers who pay 100% themselves."}</p></div>
              <Toggle checked={hasInsurance} onChange={setHasInsurance} label="Has insurance" />
            </div>
            {hasInsurance && <FormSection variant="plain" title="Insurance card"><CardFields prefix="insurance." card={card} onChange={(patch) => setCard((c) => ({ ...c, ...patch }))} /></FormSection>}
          </div>}
          {insuranceOn && editing && <p className="text-xs text-muted">Insurance cards are managed in the customer&apos;s details, under Insurance.</p>}
          </FieldErrors>
          <FormActions sticky onCancel={closeDrawer} busy={saving} disabled={!form.name.trim()} submitLabel={editing ? "Save Changes" : "Add Customer"} />
        </form>
      </Drawer>

      {/* Import Drawer */}
      <CsvImportDrawer<CustomerImportRow>
        open={showImport}
        onClose={() => setShowImport(false)}
        onSubmit={async (items) => bulkOutcome("customer", (await bulkCreateCustomers.mutateAsync(items)).data)}
        module="customers"
        effects={(items) => [`Creates ${items.length.toLocaleString()} customer${items.length === 1 ? "" : "s"}, active and without credit limits. Existing customers aren't changed.`]}
        title="Import Customers"
        itemNoun="customer"
        templateFilename="customers_template.xlsx"
        templateHeaders={CUSTOMER_CSV_HEADERS}
        templateSampleRows={[
          ["Jean Pierre", "jean@example.com", "+250 788 123 456", "Kigali", "individual"],
          ["Kigali Traders Ltd", "sales@kigalitraders.rw", "+250 788 654 321", "Nyarugenge", "business"],
        ]}
        previewColumns={[
          { key: "name", label: "Name", required: true },
          { key: "email", label: "Email", unique: true },
          { key: "phone", label: "Phone", unique: true },
          { key: "address", label: "Address" },
          { key: "customertype", label: "Type" },
        ]}
        parseRow={parseCustomerRow}
        color={COLOR}
      />

      <RecordPaymentDrawer order={recordingPaymentFor} onClose={() => setRecordingPaymentFor(null)} color={COLOR} fmt={fmt} />
    </div>
  );
}
