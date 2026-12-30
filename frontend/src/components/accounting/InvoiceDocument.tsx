import { TableScroll } from "@/components/ui/TableScroll";
import { fmtDate } from "@/lib/date";
import {
  BadgeCheck, Clock, FileText, AlertCircle, CalendarClock,
} from "lucide-react";
import { resolveUploadUrl } from "@/lib/api/client";
import { formatMoney } from "@/lib/money";
import { customerNote } from "@/lib/orders";
import type { ApiOrder, Tenant } from "@/lib/api";
import { saleDocument } from "@/lib/documentWords";
import { amountInWords } from "@/lib/amountWords";
import { Barcode } from "@/components/ui/Barcode";

// The backend's Order.status is stored Title Case ("Pending"/"Completed"/
// "Cancelled") — these keys must match exactly, not just read as labels.
// This is the order's FULFILLMENT state — whether the sale itself went
// through — deliberately distinct from payment_status (below), which is
// whether the customer has actually paid for it. A Completed order can
// still be Unpaid (a credit sale) or PartiallyPaid.
const STATUS_CONFIG: Record<string, { label: string; bg: string; text: string; icon: React.ElementType }> = {
  Pending:   { label: "Pending",   bg: "bg-amber-100",   text: "text-amber-700",   icon: Clock },
  Completed: { label: "Completed", bg: "bg-emerald-100", text: "text-emerald-700", icon: BadgeCheck },
  Cancelled: { label: "Cancelled", bg: "bg-red-100",     text: "text-red-600",     icon: AlertCircle },
  Draft:     { label: "Draft",     bg: "bg-slate-100",   text: "text-slate-600",   icon: FileText },
};

export function StatusBadge({ status }: { status: string }) {
  const cfg = STATUS_CONFIG[status] ?? STATUS_CONFIG.Draft;
  const Icon = cfg.icon;
  return (
    <span className={`inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wide px-2.5 py-1 rounded-full ${cfg.bg} ${cfg.text}`}>
      <Icon size={11} /> {cfg.label}
    </span>
  );
}

const PAYMENT_STATUS_CONFIG: Record<string, { label: string; bg: string; text: string; icon: React.ElementType }> = {
  Paid:           { label: "Paid",           bg: "bg-emerald-100", text: "text-emerald-700", icon: BadgeCheck },
  PartiallyPaid:  { label: "Partially Paid", bg: "bg-amber-100",   text: "text-amber-700",   icon: Clock },
  Unpaid:         { label: "Unpaid",         bg: "bg-red-100",     text: "text-red-600",     icon: AlertCircle },
};

export function PaymentStatusBadge({ paymentStatus, isOverdue }: { paymentStatus: string; isOverdue?: boolean }) {
  const cfg = PAYMENT_STATUS_CONFIG[paymentStatus] ?? PAYMENT_STATUS_CONFIG.Unpaid;
  const Icon = cfg.icon;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span className={`inline-flex items-center gap-1 whitespace-nowrap text-[11px] font-bold uppercase tracking-wide px-2.5 py-1 rounded-full ${cfg.bg} ${cfg.text}`}>
        <Icon size={11} /> {cfg.label}
      </span>
      {isOverdue && (
        <span className="inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wide px-2.5 py-1 rounded-full bg-red-100 text-red-600">
          <CalendarClock size={11} /> Overdue
        </span>
      )}
    </span>
  );
}

// ── The A4 invoice ("D4" layout): the same document as the server PDF (sales/service/invoice_pdf.py), so print, download and
// share all match. Issued by the business: its logo, name and details, printed in black (only the status stamp is coloured), closing like the receipt.
// Empty fields leave no line.

const TREATMENT: Record<string, string> = { standard: "Standard", zero_rated: "Zero-rated", exempt: "Exempt", out_of_scope: "Out of scope" };
const METHOD: Record<string, string> = { cash: "Cash", mobile: "Mobile money", momo: "Mobile money", mobile_money: "Mobile money", card: "Card", bank: "Bank transfer", bank_transfer: "Bank transfer", credit: "On credit", split: "Split", insurance: "Insurance" };
const method = (v?: string | null) => (v ? METHOD[v.toLowerCase()] ?? v : "");
const day = (v?: string | null) => (v ? fmtDate(v) : "");  // a timestamp reads in the business's time zone; a plain date as written
const initials = (name?: string | null) => (name ?? "").split(/\W+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "•";

function taxLabel(treatment?: string | null, rate?: number | null): string {
  if (treatment === "standard") return `${Number(rate ?? 0)}%`;
  if (treatment === "zero_rated") return "0%";
  return TREATMENT[treatment ?? ""] && treatment !== "standard" ? TREATMENT[treatment!] : "";
}

/** Net amount and VAT per treatment, from what was frozen on each line when it was priced. */
function vatSummary(o: ApiOrder): { name: string; net: number; vat: number | null }[] {
  const groups = new Map<string, { treatment: string; rate: number; net: number; vat: number }>();
  for (const i of o.items) {
    if (!i.tax_treatment || !TREATMENT[i.tax_treatment] || i.taxable_base == null) continue;
    const key = `${i.tax_treatment}:${Number(i.tax_rate ?? 0)}`;
    const g = groups.get(key) ?? { treatment: i.tax_treatment, rate: Number(i.tax_rate ?? 0), net: 0, vat: 0 };
    g.net += Number(i.taxable_base); g.vat += Number(i.tax_amount ?? 0);
    groups.set(key, g);
  }
  const order = ["standard", "zero_rated", "exempt", "out_of_scope"];
  return [...groups.values()].sort((a, b) => order.indexOf(a.treatment) - order.indexOf(b.treatment)).map((g) => ({
    name: g.treatment === "standard" ? `Standard ${g.rate}%` : g.treatment === "zero_rated" ? "Zero-rated 0%" : TREATMENT[g.treatment],
    net: g.net, vat: g.treatment === "exempt" ? null : g.vat,
  }));
}


// ── Colours: the business's brand colour (Pesaa green when it has none), with readable text on it; status colours from the design tokens.
const DEFAULT_BRAND = "#15803D";
function brandOf(t?: Tenant): string { const c = (t?.brand_color ?? "").trim(); return /^#[0-9a-f]{6}$/i.test(c) ? c : DEFAULT_BRAND; }
function onBrand(hex: string): string {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.6 ? "#ffffff" : "#111827";
}
type State = "paid" | "part" | "credit" | "void" | "open";
function paymentState(o: ApiOrder): State {
  if (o.status === "Cancelled") return "void";
  if (o.status !== "Completed") return "open";
  return o.payment_status === "Paid" ? "paid" : o.payment_status === "PartiallyPaid" ? "part" : "credit";
}
const STATUS_TEXT: Record<Exclude<State, "open">, string> = { paid: "Paid in full", part: "Part paid", credit: "Unpaid · on credit", void: "Void" };
const STAMP_TEXT: Record<Exclude<State, "open">, string> = { paid: "PAID", part: "PART PAID", credit: "ON CREDIT", void: "VOID" };
const TONE: Record<State, string> = { paid: "var(--success)", part: "var(--warning)", credit: "var(--error)", void: "var(--error)", open: "var(--muted)" };

/** The invoice / order document, shared by every place a sale is shown or printed (Sales, Accounting > Invoices, the POS).
 *  The same layout as the server PDF (sales/service/order_document_pdf.py): change one, change the other. Nothing is shown that the
 *  business or the sale doesn't have, and there is no QR code or fiscal number (only a certified tax device issues those). */
export function InvoiceDocument({ order, tenant, onReversePayment }: {
  order: ApiOrder; tenant: Tenant | undefined;
  /** Kept for callers; the document uses the business's own brand colour. */
  brandColor: string;
  /** Kept for callers; amounts are shown in the order's own currency with its code, like the PDF. */
  fmt: (v: number) => string;
  /** Optional — only the interactive on-screen instance should pass this, not the print portal's. The button is print:hidden. */
  onReversePayment?: (paymentId: string) => void;
}) {
  const brand = brandOf(tenant), ink = onBrand(brand);
  const base = tenant?.currency || "USD";
  const currency = order.currency_code || base;
  const m = (v: number | string | null | undefined) => formatMoney(Number(v ?? 0), currency, { showCode: true });
  const name = tenant?.name || "";
  const doc = saleDocument(order.order_number);
  const state = paymentState(order);
  const owing = order.status === "Completed" && Number(order.outstanding_balance) > 0;
  const overdue = order.is_overdue && (state === "part" || state === "credit");
  const showUnit = order.items.some((i) => i.unit);
  const showDiscount = order.items.some((i) => Number(i.discount) > 0);
  const showVat = order.items.some((i) => !!i.tax_treatment && !!TREATMENT[i.tax_treatment]);
  const inclusive = (tenant?.vat_pricing_mode ?? "inclusive") === "inclusive";
  const vat = vatSummary(order);
  const vatRates = [...new Set(order.items.filter((i) => i.tax_treatment === "standard").map((i) => `${Number(i.tax_rate ?? 0)}%`))];
  const units = order.items.reduce((n, i) => n + Number(i.quantity), 0);
  const received = order.payments.filter((p) => p.status !== "Reversed");
  const note = customerNote(order.notes);
  const place = [tenant?.address, [tenant?.city, tenant?.country].filter(Boolean).join(", "), tenant?.tin ? `TIN ${tenant.tin}` : "", tenant?.vat_enabled && tenant?.vat_number ? `VAT No ${tenant.vat_number}` : ""].filter(Boolean).join(" · ");
  const terms = (tenant?.quotation_terms ?? "").split("\n").map((l) => l.trim()).filter(Boolean);
  const howToPay = [
    ...(owing ? [<>Please pay {Number(order.amount_paid) ? "the balance of " : ""}<strong>{m(order.outstanding_balance)}</strong>{order.due_date ? <> by <strong>{day(order.due_date)}</strong></> : null}.</>] : []),
    ...terms,
  ];
  const facts: [string, React.ReactNode][] = [
    [doc.dateLabel, day(order.ordered_at)],
    ...(owing && order.due_date ? [["Due date", day(order.due_date)] as [string, string]] : order.payment_method ? [["Payment", method(order.payment_method)] as [string, string]] : []),
    ...(order.branch_name ? [["Branch", order.branch_name] as [string, string]] : []),
    ...(order.sales_order_number ? [["Order ref.", order.sales_order_number] as [string, string]] : []),
    ...(order.quotation_number ? [["Quotation ref.", order.quotation_number] as [string, string]] : []),
    ["Status", <span key="s" style={{ color: TONE[state] }}>● {state === "open" ? order.status : STATUS_TEXT[state]}{overdue ? " · overdue" : ""}</span>],
  ];
  const creditDays = state === "credit" && order.due_date && order.ordered_at
    ? Math.round((new Date(`${order.due_date}T00:00:00`).getTime() - new Date(new Date(order.ordered_at).toDateString()).getTime()) / 86400000) : null;
  const row = (k: React.ReactNode, v: React.ReactNode, key?: string) => <div key={key ?? String(k)} className="flex justify-between gap-4 py-1"><span className="text-muted">{k}</span><span className="text-right tabular-nums text-foreground">{v}</span></div>;
  const cap = (t: string) => <p className="text-[10px] font-bold uppercase tracking-wider" style={{ color: brand }}>{t}</p>;
  const dueTone = state === "part" ? "var(--warning)" : "var(--error)";
  const due = { fg: dueTone, bg: `color-mix(in srgb, ${dueTone} 7%, white)`, line: `color-mix(in srgb, ${dueTone} 40%, white)` };

  return (
    // Print the colours as they look on screen (browsers drop background colours by default).
    <div className="pesaa-paper flex h-full flex-col bg-white text-foreground" style={{ printColorAdjust: "exact", WebkitPrintColorAdjust: "exact" }}>
      {/* The business's colour band: logo, name and address line; the document title and number */}
      <header className="flex flex-col gap-4 px-5 py-5 sm:flex-row sm:items-center sm:justify-between sm:px-8" style={{ backgroundColor: brand, color: ink }}>
        <div className="flex min-w-0 items-center gap-3">
          {tenant?.logo_url
            // eslint-disable-next-line @next/next/no-img-element
            ? <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-lg bg-white p-1"><img src={resolveUploadUrl(tenant.logo_url) ?? undefined} alt={name} className="max-h-full max-w-full object-contain" /></span>
            : <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-white text-base font-bold" style={{ color: brand }} aria-hidden>{initials(name)}</span>}
          <div className="min-w-0">
            <p className="truncate text-base font-bold uppercase tracking-wide">{name}</p>
            {place && <p className="text-[11px] opacity-90">{place}</p>}
          </div>
        </div>
        <div className="sm:text-right">
          <p className="text-3xl font-light uppercase tracking-[0.25em]">{doc.title}</p>
          <p className="mt-0.5 text-sm"><span className="text-[11px] opacity-80">{doc.title} no.</span> <span className="font-mono font-bold">{order.order_number}</span></p>
        </div>
      </header>

      <div className="flex-1 space-y-6 overflow-y-auto px-5 py-6 sm:px-8 print:overflow-visible">
        {/* The facts strip */}
        <dl className="flex flex-wrap overflow-hidden rounded-lg border border-border">
          {facts.map(([k, v]) => (
            <div key={k} className="min-w-[8.5rem] flex-1 border-r border-border px-3 py-2 last:border-r-0">
              <dt className="text-[9.5px] font-bold uppercase tracking-wider text-muted">{k}</dt>
              <dd className="mt-0.5 text-[13px] font-semibold">{v}</dd>
            </div>
          ))}
        </dl>

        {/* Bill to and from */}
        <section className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-lg p-4" style={{ backgroundColor: `color-mix(in srgb, ${brand} 8%, white)` }}>
            {cap("Bill to")}
            {order.customer ? <>
              <p className="mt-1.5 text-[15px] font-bold">{order.customer.name}</p>
              <div className="mt-0.5 space-y-0.5 text-xs">
                {order.customer.address && <p>{order.customer.address}</p>}
                {order.customer.phone && <p>Tel {order.customer.phone}</p>}
                {order.customer.email && <p>{order.customer.email}</p>}
                {order.customer.tin && <p>TIN {order.customer.tin}</p>}
              </div>
            </> : <p className="mt-1.5 text-[15px] font-bold">Walk-in customer</p>}
          </div>
          <div className="rounded-lg border border-border p-4">
            {cap("From")}
            <div className="mt-1.5 space-y-0.5 text-xs">
              {tenant?.phone && <p>Tel {tenant.phone}</p>}
              {tenant?.email && <p>{tenant.email}</p>}
              {tenant?.website && <p>{tenant.website}</p>}
              {order.salesperson_name && <p>Served by <strong>{order.salesperson_name}</strong></p>}
            </div>
          </div>
        </section>

        {/* The lines */}
        <div>
          <TableScroll><table className="w-full min-w-[620px] text-[13px]">
            <thead>
              <tr className="text-[10px] uppercase tracking-wider" style={{ backgroundColor: brand, color: ink }}>
                <th className="w-8 px-2 py-2 text-center font-bold">#</th>
                <th className="px-2 py-2 text-left font-bold">Description</th>
                <th className="px-2 py-2 text-right font-bold">Qty</th>
                {showUnit && <th className="px-2 py-2 text-left font-bold">Unit</th>}
                <th className="px-2 py-2 text-right font-bold">Unit price</th>
                {showDiscount && <th className="px-2 py-2 text-right font-bold">Discount</th>}
                {showVat && <th className="px-2 py-2 text-center font-bold">VAT</th>}
                <th className="px-2 py-2 text-right font-bold">Amount</th>
              </tr>
            </thead>
            <tbody>
              {order.items.map((item, n) => (
                <tr key={item.id} className="border-b border-border align-middle even:bg-surface/60">
                  <td className="px-2 py-2.5 text-center text-xs text-muted">{n + 1}</td>
                  <td className="px-2 py-2.5"><p>{item.product_name}</p>{(item.sku || item.variant_attributes) && <p className="font-mono text-[10.5px] text-muted">{[item.sku, Object.entries(item.variant_attributes ?? {}).map(([k, v]) => `${k}: ${v}`).join(" · ")].filter(Boolean).join(" · ")}</p>}</td>
                  <td className="px-2 py-2.5 text-right tabular-nums">{Number(item.quantity)}</td>
                  {showUnit && <td className="px-2 py-2.5 text-xs text-muted">{item.unit ?? ""}</td>}
                  <td className="px-2 py-2.5 text-right tabular-nums">{m(item.unit_price)}</td>
                  {showDiscount && <td className="px-2 py-2.5 text-right tabular-nums text-muted">{Number(item.discount) > 0 ? m(item.discount) : "—"}</td>}
                  {showVat && <td className="px-2 py-2.5 text-center"><span className="rounded bg-surface px-1.5 py-0.5 text-[10.5px] text-muted">{taxLabel(item.tax_treatment, item.tax_rate) || "—"}</span></td>}
                  <td className="px-2 py-2.5 text-right font-bold tabular-nums">{m(item.line_total)}</td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
          <div className="mt-1.5 flex flex-wrap justify-between gap-2 text-[11px] text-muted">
            <span>{order.items.length} item{order.items.length === 1 ? "" : "s"} · {units} units</span>
            <span>Amounts in {currency}{showVat ? ` · prices ${inclusive ? "include" : "exclude"} VAT${vatRates.length ? ` ${vatRates.join(", ")}` : ""}` : ""}</span>
          </div>
        </div>

        {/* Left: amount in words, VAT, how to pay, notes. Right: totals, what was paid, what is due, the stamp. */}
        <section className="grid gap-6 sm:grid-cols-[minmax(0,1fr)_19rem]">
          <div className="min-w-0 space-y-5">
            <div className="rounded-lg bg-surface px-4 py-3">
              <p className="text-[10px] font-bold uppercase tracking-wider text-muted">Amount in words</p>
              <p className="mt-1 text-[13px] font-semibold">{amountInWords(order.total, currency)}</p>
            </div>
            {vat.length > 0 && (Number(order.tax) > 0 || vat.length > 1) && (
              <div>
                {cap("VAT summary")}
                <table className="mt-1.5 w-full text-xs">
                  <thead><tr className="border-b border-border text-muted"><th className="py-1 text-left font-normal">Rate</th><th className="py-1 text-right font-normal">Net amount</th><th className="py-1 text-right font-normal">VAT</th></tr></thead>
                  <tbody>{vat.map((r) => <tr key={r.name}><td className="py-1">{r.name}</td><td className="py-1 text-right tabular-nums">{m(r.net)}</td><td className="py-1 text-right tabular-nums">{r.vat == null ? "—" : m(r.vat)}</td></tr>)}</tbody>
                </table>
              </div>
            )}
            {(owing || howToPay.length > 0) && (
              <div className="space-y-1 text-xs">
                {cap("How to pay")}
                {howToPay.map((l, n) => <p key={n}>{l}</p>)}
                <p>Use <strong>{order.order_number}</strong> as the payment reference.</p>
              </div>
            )}
            {note && <div className="space-y-1 text-xs">{cap("Notes")}<p>{note}</p></div>}
          </div>

          <div className="space-y-2.5 text-[13px]">
            {(Number(order.discount) > 0 || Number(order.tax) > 0 || showVat) && (
              <div>
                {Number(order.discount) > 0 && <>{row("Subtotal", m(order.subtotal))}{row("Discount", `− ${m(order.discount)}`)}</>}
                {(Number(order.tax) > 0 || showVat) && <>{row("Amount excl. VAT", m(Number(order.total) - Number(order.tax)))}{row(inclusive ? "VAT (included)" : "VAT", m(order.tax))}</>}
              </div>
            )}
            <div className="flex items-center justify-between gap-3 rounded-lg px-4 py-3" style={{ backgroundColor: brand, color: ink }}>
              <span className="text-xs font-bold">TOTAL</span><span className="text-xl font-bold tabular-nums">{m(order.total)}</span>
            </div>
            {currency !== base && order.base_total != null && order.exchange_rate != null && <div>
              {row(`In ${base}`, formatMoney(Number(order.base_total), base, { showCode: true }))}
              {row("Exchange rate", `1 ${currency} = ${formatMoney(Number(order.exchange_rate), base, { showCode: true })}`)}
            </div>}
            {order.status === "Completed" && (
              <div className="rounded-lg border border-border px-3 py-2 text-xs">
                {creditDays != null && row("Terms", <strong>{creditDays > 0 ? `${creditDays} days credit` : "Due on receipt"}</strong>)}
                {order.approved_by_name && row("Credit approved by", <strong>{order.approved_by_name}</strong>)}
                {order.payments.map((p) => {
                  const reversed = p.status === "Reversed";
                  const label = ["Paid", method(p.payment_method), day(p.paid_at), p.reference_number ? `ref. ${p.reference_number}` : ""].filter(Boolean).join(" · ");
                  return (
                    <div key={p.id} className={`flex items-start justify-between gap-3 py-1 ${reversed ? "print:hidden" : ""}`}>
                      <span className={reversed ? "text-muted/70 line-through" : "text-muted"}>{label}{reversed ? ` — reversed${p.reversal_reason ? `: ${p.reversal_reason}` : ""}` : ""}</span>
                      <span className="flex shrink-0 items-center gap-2 tabular-nums">{!reversed && p.status === "Completed" && p.payment_method !== "insurance" && onReversePayment && <button type="button" onClick={() => onReversePayment(p.id)} className="font-semibold text-destructive hover:underline print:hidden">Reverse</button>}{m(p.amount)}</span>
                    </div>
                  );
                })}
                {(received.length > 1 || (received.length > 0 && owing) || state === "credit") && row(owing ? "Paid so far" : "Total paid", <strong>{m(order.amount_paid)}</strong>)}
                {!owing && row("Balance due", <strong style={{ color: "var(--success)" }}>{m(0)}</strong>)}
              </div>
            )}
            {owing && (
              <div className="flex items-center justify-between gap-3 rounded-lg border px-4 py-3" style={{ backgroundColor: due.bg, borderColor: due.line, color: due.fg }}>
                <span><span className="block text-[11px] font-bold">{Number(order.amount_paid) ? "BALANCE DUE" : "AMOUNT DUE"}</span>{order.due_date && <span className="block text-[10.5px]">by {day(order.due_date)}</span>}</span>
                <span className="text-lg font-bold tabular-nums">{m(order.outstanding_balance)}</span>
              </div>
            )}
            {state !== "open" && (
              <div className="flex justify-end pt-1">
                <span className="-rotate-6 rounded-md border-2 px-3 py-1 text-base font-bold tracking-[0.15em]" style={{ borderColor: TONE[state], color: TONE[state] }}>{overdue ? "OVERDUE" : STAMP_TEXT[state]}</span>
              </div>
            )}
          </div>
        </section>

        {/* Signatures and the closing */}
        <section className="grid gap-8 pt-6 sm:grid-cols-2">
          {/* Signed when the goods are handed over: the customer confirms receipt, the business confirms the sale */}
          <p className="border-t border-border pt-1.5 text-[11px] text-muted">Customer signature</p>
          <p className="border-t border-border pt-1.5 text-[11px] text-muted">Authorised signature · {name || "the business"}</p>
        </section>
        <footer className="flex flex-wrap items-end justify-between gap-2 border-t-2 pt-3" style={{ borderColor: brand }}>
          <div>
            <p className="text-[14px] font-bold" style={{ color: brand }}>Thank you for doing business with {name.trim() || "us"}!</p>
            {tenant?.phone && <p className="text-[11px] text-muted">Questions? Call {tenant.phone}.</p>}
          </div>
          <div className="flex flex-col items-end gap-1">
            {/* The order number as a barcode: scan it at the till or in Sales to find this sale */}
            <Barcode value={order.order_number} height={34} module={1.2} className="text-foreground" />
            <p className="text-[10px] text-muted">Powered by <strong className="font-semibold text-foreground">Pesaa</strong></p>
          </div>
        </footer>
      </div>
    </div>
  );
}
