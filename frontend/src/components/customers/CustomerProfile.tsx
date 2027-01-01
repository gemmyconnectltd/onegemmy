"use client";
import { TableScroll } from "@/components/ui/TableScroll";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, FileText, Mail, MapPin, Phone, ShoppingCart } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { useAppConfig } from "@/lib/appConfig";
import { useCustomerProfile, useCustomerRecords, useSetCustomerStatus } from "@/lib/api/hooks";
import { CustomerActionsMenu } from "@/components/customers/CustomerActionsMenu";
import { useCan } from "@/lib/can";
import { toast } from "@/lib/feedback";
import { apiErrorMessage } from "@/lib/api/errors";
import type { ApiCustomer, CustomerSection, CustomerSectionPage } from "@/lib/api/sales";
import { formatMoney } from "@/lib/money";
import { Button, buttonVariants } from "@/components/ui/Button";
import { PageLoader } from "@/components/ui/PageLoader";
import { CustomerInsurancePanel } from "@/components/insurance/CustomerInsurance";
import { SaleDocumentById } from "@/components/sales/SaleDocumentDrawer";
import { BranchFilter, FinancialError } from "@/components/accounting/FinancialShared";
import { TableState } from "@/components/ui/TableState";

type Row = CustomerSectionPage["items"][number];
const date = (v: unknown) => v ? new Intl.DateTimeFormat("en", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(String(v).slice(0, 10) + "T00:00:00Z")) : "–";
const COLUMNS: Record<CustomerSection, { label: string; cell: (row: Row, money: (v: unknown, c?: unknown) => string) => React.ReactNode; right?: boolean }[]> = {
  orders: [
    { label: "Order", cell: r => r.order_number }, { label: "Date", cell: r => date(r.ordered_at) }, { label: "Status", cell: r => r.status },
    { label: "Total", right: true, cell: (r, m) => m(r.total, r.currency) }, { label: "Paid", right: true, cell: (r, m) => m(r.amount_paid, r.currency) }, { label: "Due", cell: r => date(r.due_date) },
  ],
  payments: [
    { label: "Reference", cell: r => r.reference }, { label: "Date", cell: r => date(r.paid_at) }, { label: "Order", cell: r => r.order_number },
    { label: "Method", cell: r => r.payment_method ?? "–" }, { label: "Status", cell: r => r.status }, { label: "Amount", right: true, cell: (r, m) => m(r.amount, r.currency) },
  ],
  returns: [
    { label: "Return", cell: r => r.return_number }, { label: "Date", cell: r => date(r.return_date) }, { label: "Status", cell: r => r.status },
    { label: "Reason", cell: r => r.reason ?? "–" }, { label: "Refund", right: true, cell: (r, m) => m(r.refund_amount, r.currency) },
  ],
  debts: [
    { label: "Reference", cell: r => r.reference }, { label: "Issued", cell: r => date(r.issue_date) }, { label: "Due", cell: r => date(r.due_date) },
    { label: "Original", right: true, cell: (r, m) => m(r.original, r.currency) }, { label: "Paid", right: true, cell: (r, m) => m(r.paid, r.currency) },
    { label: "Outstanding", right: true, cell: (r, m) => m(r.outstanding, r.currency) },
    { label: "Status", cell: r => r.is_overdue ? "Overdue" : r.status === "WrittenOff" ? "Written off" : r.status === "PartiallyPaid" ? "Partially paid" : r.status },
  ],
};
const TYPE_LABEL: Record<string, string> = { individual: "Individual", business: "Business", vip: "VIP", wholesale: "Wholesale", distributor: "Distributor", reseller: "Reseller" };
const TITLES: Record<CustomerSection, string> = { orders: "Sales", payments: "Payments", returns: "Returns", debts: "Debts" };

export function CustomerProfileScreen({
  id,
  backHref = "/customers",
  backLabel = "Customers",
}: {
  id: string;
  backHref?: string;
  backLabel?: string;
}) {
  const { user, activeBranchId } = useAuth();
  const { currency } = useAppConfig();
  const query = useCustomerProfile(id, activeBranchId, user?.tenantId);
  const money = (value: unknown, code?: unknown) => formatMoney(Number(value ?? 0), String(code ?? query.data?.currency ?? currency), { showCode: true });
  const [tab, setTab] = useState<CustomerSection>("orders");
  const can = useCan();
  const canSell = can("pos", "create") || can("orders", "create");
  const setStatus = useSetCustomerStatus();
  if (query.isLoading) return <PageLoader variant="page" />;
  if (query.error || !query.data) return <div className="space-y-3"><FinancialError error={query.error} /><Link href={backHref} className="text-xs font-semibold text-accent">Back to {backLabel.toLowerCase()}</Link></div>;
  const { customer, summary, sections, deals } = query.data;
  const visible = (Object.keys(sections) as CustomerSection[]).filter(key => sections[key]);
  const active = visible.includes(tab) ? tab : visible[0];
  const figures = [
    summary.lifetime_sales !== undefined && { label: "Lifetime sales", value: money(summary.lifetime_sales) },
    summary.outstanding !== undefined && { label: "Owes you", value: money(summary.outstanding), tone: Number(summary.outstanding) > 0 ? "text-(--warning)" : "" },
    summary.overdue !== undefined && Number(summary.overdue) > 0 && { label: "Overdue", value: money(summary.overdue), tone: "text-(--error)" },
    summary.completed_orders !== undefined && { label: "Orders", value: String(summary.completed_orders) },
    summary.last_order_at !== undefined && { label: "Last order", value: date(summary.last_order_at) },
    summary.refunded !== undefined && Number(summary.returns) > 0 && { label: `Refunded (${summary.returns})`, value: money(summary.refunded) },
    deals !== null && Number(deals) > 0 && { label: "Deals", value: String(deals) },
  ].filter(Boolean) as { label: string; value: string; tone?: string }[];
  const status = customer ? ((customer as ApiCustomer).status ?? (customer.is_active ? "active" : "inactive")) : null;
  const statusBadge = status === "active" ? ["Active", "success"] : status === "archived" ? ["Archived", "neutral"] : status ? ["Inactive", "warning"] : null;
  const initials = query.data.name.split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase();
  return <div className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <Link href={backHref} className="inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline"><ArrowLeft size={13} aria-hidden />{backLabel}</Link>
      <div className="w-44"><BranchFilter /></div>
    </div>
    {/* Header card, like a product's: who it is, the figures that matter, the actions */}
    <header className="flex flex-col gap-5 rounded-xl border border-border bg-card p-5 shadow-sm lg:flex-row lg:items-start">
      <span aria-hidden className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-(--primary)/10 text-xl sm:h-20 sm:w-20 sm:text-2xl font-bold text-(--primary)">{initials}</span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="pesaa-page-title break-words">{query.data.name}</h1>
          {statusBadge && <span className={`pesaa-badge pesaa-badge-${statusBadge[1]}`}><span className="h-1 w-1 rounded-full bg-current" aria-hidden />{statusBadge[0]}</span>}
        </div>
        {customer && <p className="mt-1 text-sm text-muted">{TYPE_LABEL[customer.customer_type] ?? customer.customer_type} · Customer since {date(customer.created_at)}{customer.tin ? ` · TIN ${customer.tin}` : ""}</p>}
        {figures.length > 0 && <dl className="mt-4 flex flex-wrap gap-x-8 gap-y-3">{figures.map((f) => <div key={f.label} className="min-w-0">
          <dt className="text-xs text-muted">{f.label}</dt>
          <dd className={`mt-0.5 whitespace-nowrap text-lg sm:text-xl font-extrabold tracking-tight tabular-nums ${f.tone ?? ""}`}>{f.value}</dd>
        </div>)}</dl>}
      </div>
      <div className="flex shrink-0 flex-row flex-wrap gap-2 lg:w-48 lg:flex-col">
        {customer && status === "active" && canSell && <Link href={`/pos?customer=${id}`} className={`${buttonVariants({ variant: "default" })} lg:w-full`}><ShoppingCart size={15} aria-hidden />Create sale</Link>}
        {sections.debts && <Link href={`/debts/statements?kind=receivable&party=${id}`} className={`${buttonVariants({ variant: "outline" })} lg:w-full`}><FileText size={15} aria-hidden />Account statement</Link>}
        {customer && <div className="lg:self-end"><CustomerActionsMenu customer={customer as ApiCustomer} showView={false}
          onStatus={(next) => setStatus.mutate({ id, status: next }, { onSuccess: () => toast(`${query.data!.name} is now ${next}.`, "success"), onError: (e) => toast(apiErrorMessage(e, "Couldn't change the status"), "error") })} /></div>}
      </div>
    </header>
    {customer && <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
      <section aria-label="Contact details" className="rounded-xl border border-border bg-card p-5">
        <h2 className="mb-3 text-sm font-semibold">Contact details</h2>
        <dl className="space-y-2.5 text-sm">
          <div className="flex items-center gap-2"><dt className="sr-only">Phone</dt><Phone size={14} className="text-muted" aria-hidden /><dd>{customer.phone ? <a className="hover:underline" href={`tel:${customer.phone}`}>{customer.phone}</a> : <span className="text-muted">No phone</span>}</dd></div>
          <div className="flex items-center gap-2"><dt className="sr-only">Email</dt><Mail size={14} className="text-muted" aria-hidden /><dd className="min-w-0 truncate">{customer.email ? <a className="hover:underline" href={`mailto:${customer.email}`}>{customer.email}</a> : <span className="text-muted">No email</span>}</dd></div>
          <div className="flex items-start gap-2"><dt className="sr-only">Address</dt><MapPin size={14} className="mt-0.5 shrink-0 text-muted" aria-hidden /><dd className={customer.address ? "" : "text-muted"}>{customer.address || "No address"}</dd></div>
          <div className="flex items-center gap-2"><dt className="text-muted">TIN</dt><dd className={customer.tin ? "font-semibold" : "text-muted"}>{customer.tin || "Not recorded"}</dd></div>
          {customer.credit_daily_limit && <div className="flex items-center gap-2"><dt className="text-muted">Daily credit limit</dt><dd className="font-semibold">{money(customer.credit_daily_limit)}</dd></div>}
        </dl>
      </section>
      <CustomerInsurancePanel customerId={id} customerName={query.data.name} />
    </div>}
    {!active ? <p className="rounded-xl border border-border bg-card p-6 text-sm text-muted">You don’t have permission to view this customer’s sales, payments, returns or debts.</p> : <section className="rounded-xl border border-border bg-card">
      <div role="tablist" aria-label="Customer records" className="flex overflow-x-auto border-b border-border" onKeyDown={event => {
        if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
        const next = visible[(visible.indexOf(active) + (event.key === "ArrowRight" ? 1 : visible.length - 1)) % visible.length];
        setTab(next); event.currentTarget.querySelector<HTMLElement>(`#cust-tab-${next}`)?.focus();
      }}>{visible.map(key => <button key={key} id={`cust-tab-${key}`} role="tab" type="button" aria-selected={active === key} aria-controls={`cust-panel-${key}`} tabIndex={active === key ? 0 : -1} onClick={() => setTab(key)}
        className={`whitespace-nowrap border-b-2 px-4 py-3 text-xs font-semibold ${active === key ? "border-accent text-accent" : "border-transparent text-muted hover:text-foreground"}`}>{TITLES[key]} <span className="text-muted">({sections[key]!.total})</span></button>)}</div>
      <SectionTable key={active} id={id} section={active} initial={sections[active]!} money={money} branch={activeBranchId} tenant={user?.tenantId} />
    </section>}
  </div>;
}

function SectionTable({ id, section, initial, money, branch, tenant }: { id: string; section: CustomerSection; initial: CustomerSectionPage; money: (v: unknown, c?: unknown) => string; branch: string | null; tenant?: string | null }) {
  const [page, setPage] = useState(1);
  const more = useCustomerRecords(id, section, page, branch, page > 1, tenant);
  const data = page === 1 ? initial : more.data;
  const [openOrder, setOpenOrder] = useState<string | null>(null);
  const columns = COLUMNS[section];
  const pages = Math.max(1, Math.ceil(initial.total / 10));
  return <div role="tabpanel" id={`cust-panel-${section}`} aria-labelledby={`cust-tab-${section}`} tabIndex={0} className="outline-offset-4">
    {more.error && <FinancialError error={more.error} />}
    {!data ? (more.error ? null : <div className="p-5"><TableState loading /></div>) : !data.items.length ? <p className="px-5 py-12 text-center text-sm text-muted">No {TITLES[section].toLowerCase()} recorded for this customer{branch ? " in this branch" : ""}.</p> : <div className="overflow-x-auto"><TableScroll label="Customer transactions"><table className="w-full min-w-[640px] text-left text-[12px]">
      <caption className="sr-only">{TITLES[section]}</caption>
      <thead className="border-b border-border bg-surface/50 text-xs text-muted"><tr>{columns.map(c => <th key={c.label} scope="col" className={`px-4 py-3 font-semibold ${c.right ? "text-right" : ""}`}>{c.label}</th>)}{section === "orders" && <th scope="col" className="px-4 py-3"><span className="sr-only">Actions</span></th>}</tr></thead>
      <tbody className="divide-y divide-border">{data.items.map(row => <tr key={String(row.id)}>{columns.map(c => <td key={c.label} className={`whitespace-nowrap px-4 py-3 tabular-nums ${c.right ? "text-right" : ""}`}>{c.cell(row, money)}</td>)}{section === "orders" && <td className="px-4 py-3 text-right"><Button size="sm" variant="ghost" aria-label={`View invoice ${row.order_number}`} onClick={() => setOpenOrder(String(row.id))}>Invoice</Button></td>}</tr>)}</tbody>
    </table></TableScroll></div>}
    {pages > 1 && <div className="flex items-center justify-between gap-2 border-t border-border px-4 py-3 text-xs text-muted"><span>{initial.total} records · Page {page} of {pages}</span><div className="flex gap-2"><Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><Button variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button></div></div>}
    {openOrder && <SaleDocumentById orderId={openOrder} onClose={() => setOpenOrder(null)} />}
  </div>;
}
