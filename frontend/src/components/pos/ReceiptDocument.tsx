/* Receipt logos are cloned into an isolated print document and must remain native images. */
/* eslint-disable @next/next/no-img-element */
import { titleCase } from "@/lib/textCase";
import { fmtDate, fmtTime } from "@/lib/date";
import qrcode from "qrcode-generator";
import { API_BASE, resolveUploadUrl } from "@/lib/api/client";
import type { Tenant } from "@/lib/api";
import type { SaleResult } from "./types";
import { VAT_LABELS } from "@/lib/api/sales";

export const paymentLabel = (method: string) => ({ cash: "Cash", mobile: "Mobile Money", mobile_money: "Mobile Money", momo: "Mobile Money", card: "Card", split: "Split payment", bank: "Bank", bank_transfer: "Bank", insurance: "Insurance" })[method] ?? method;

/** How a sale was paid, as receipt lines: one method ("Cash"), or "Split" followed by each method and its amount. */
export function paymentLines(sale: Pick<SaleResult, "payment" | "tenders">, money: (n: number) => string): [string, string][] {
  const tenders = sale.tenders ?? [];
  // An insured sale: the insurer's part, then what the customer paid.
  if (tenders.some((t) => t.method === "insurance")) return tenders.map((t): [string, string] => [t.method === "insurance" ? "Insurance covers" : `Customer paid (${paymentLabel(t.method)})`, money(t.amount)]);
  if (tenders.length > 1) return [["Payment Method", "Split"], ...tenders.map((t): [string, string] => [`  ${paymentLabel(t.method)}`, money(t.amount)])];
  return [["Payment Method", paymentLabel(tenders[0]?.method ?? sale.payment)]];
}

/** What the receipt's QR code opens: a signed link where the customer downloads this receipt as a PDF (no account needed), never
 *  the business website. None before the sale is saved. */
export function receiptQrTarget(sale: SaleResult): { url: string; caption: string } | null {
  if (!sale.backendOrderId || !sale.receiptToken) return null;
  return { url: `${API_BASE}/public/receipts/${sale.backendOrderId}.pdf?t=${sale.receiptToken}`, caption: "Scan to download this receipt" };
}

/** A QR code (as SVG markup) for a link. */
export function qrSvg(url: string): string {
  const code = qrcode(0, "M");
  code.addData(url);
  code.make();
  return code.createSvgTag({ cellSize: 2, margin: 0, scalable: true });
}

// The sale's date and time in the business's time zone, as on every other screen and the PDF receipt.
const day = (d: Date | string) => fmtDate(d);
const clock = (d: Date | string) => fmtTime(d);

/** Single receipt rendering for viewing and isolated printing, using the persisted completed sale: the business, the order
 *  (number, date, time, branch, cashier, salesperson, customer), the products, the totals and the payment. */
export function ReceiptDocument({ sale, tenant, currencySymbol, fmt, vatEnabled }: {
  sale: SaleResult; tenant?: Tenant; currencySymbol: string; fmt: (value: number) => string; vatEnabled: boolean;
}) {
  const money = (value: number) => `${currencySymbol} ${fmt(value)}`;
  const qrTarget = receiptQrTarget(sale);
  const qr = qrTarget ? qrSvg(qrTarget.url) : null;
  const row = (label: string, value: string) => <div className="receipt-row flex justify-between gap-3 py-0.5"><span className="font-semibold">{label}</span><strong className="text-right tabular-nums">{value}</strong></div>;
  const info = (label: string, value: string | null | undefined) => value ? <div className="receipt-info flex justify-between gap-3"><span className="text-muted">{label}</span><span className="text-right font-bold">{value}</span></div> : null;
  const address = tenant ? [tenant.address, tenant.city, tenant.country].filter(Boolean).join(", ") : "";
  const contact = tenant ? [tenant.phone, tenant.email].filter(Boolean).join(" · ") : "";
  const tax = [tenant?.tin ? `TIN ${tenant.tin}` : "", vatEnabled && tenant?.vat_number ? `VAT ${tenant.vat_number}` : ""].filter(Boolean).join(" · ");
  // One VAT rate on the sale: shown with the label ("VAT 18%"); several rates are broken down below.
  const rates = [...new Set((sale.vatBreakdown ?? []).filter((g) => g.tax > 0).map((g) => g.rate))];
  const vatLabel = `VAT${rates.length === 1 && rates[0] ? ` ${rates[0]}%` : ""}${sale.vatExclusive ? "" : " (included)"}`;
  const settled = !(sale.balanceDue && sale.balanceDue > 0);
  const insured = (sale.tenders ?? []).some((t) => t.method === "insurance");
  return <article className="pos-receipt bg-card p-4 text-xs text-foreground" data-pos-receipt>
    <header className="receipt-heading mb-3 border-b border-dashed border-border pb-3 text-center">
      {tenant?.logo_url && <div className="receipt-logo-frame mx-auto mb-2 flex h-16 w-16 items-center justify-center overflow-hidden rounded-xl border border-border bg-white p-1.5">
        <img className="receipt-logo max-h-full max-w-full object-contain" src={resolveUploadUrl(tenant.logo_url) ?? undefined} alt={tenant.name} /></div>}
      <h1 className="text-base font-bold">{tenant?.name ?? "Order"}</h1>
      {address && <p className="font-semibold text-muted">{address}</p>}
      {contact && <p className="font-semibold text-muted">{contact}</p>}
      {tax && <p className="font-semibold">{tax}</p>}
    </header>
    <section className="receipt-order mb-3 border-b border-dashed border-border pb-3">
      <p className="receipt-title mb-2 text-center text-[11px] font-semibold uppercase tracking-[0.2em] text-muted">Sales Receipt</p>
      {info("Receipt No.", sale.orderId)}{info("Date & Time", `${day(sale.timestamp)}, ${clock(sale.timestamp)}`)}{info("Branch", sale.branchName)}
      {info("Customer", sale.customerName || "Walk-in customer")}{info("Customer TIN", sale.customerTin)}
      {info("Cashier", sale.cashierName)}{sale.salespersonName !== sale.cashierName && info("Salesperson", sale.salespersonName)}
    </section>
    <table className="receipt-items w-full table-fixed text-left">
      <thead><tr><th className="receipt-num w-[7%] border-b border-border pb-1.5 text-[10px] font-bold text-muted">#</th>
        <th className="border-b border-border pb-1.5 text-[10px] font-bold text-muted">Product Description</th>
        <th className="receipt-qty w-[11%] border-b border-border pb-1.5 text-center text-[10px] font-bold text-muted">Qty</th>
        <th className="w-[21%] border-b border-border pb-1.5 text-right text-[10px] font-bold text-muted">Unit Price</th>
        <th className="w-[23%] border-b border-border pb-1.5 text-right text-[10px] font-bold text-muted">Total</th></tr></thead>
      <tbody>{sale.items.map((item, index) => <tr key={item.id} className="border-b border-dotted border-border/70 last:border-0">
        <td className="receipt-num py-1.5 align-top tabular-nums text-muted">{index + 1}</td>
        <td className="py-1.5 pr-2 align-top"><p className="receipt-item-name break-words font-bold">{titleCase(item.name)}</p>
          {item.packaging_id && item.unit_name && <small className="receipt-meta block text-muted">{item.unit_name}{item.units_per_package ? ` of ${Number(item.units_per_package)}` : ""}</small>}
          {item.variant_attributes && <small className="receipt-meta block text-muted">{Object.values(item.variant_attributes).filter(Boolean).map((a) => titleCase(String(a))).join(" · ")}</small>}
          {item.discount > 0 && <small className="receipt-meta block font-semibold text-muted">Discount −{money(item.discount)}</small>}</td>
        <td className="receipt-qty py-1.5 text-center align-top font-bold tabular-nums">{item.qty}</td>
        <td className="py-1.5 text-right align-top tabular-nums">{fmt(item.price)}</td>
        <td className="py-1.5 text-right align-top font-bold tabular-nums">{fmt(item.price * item.qty - item.discount)}</td></tr>)}</tbody>
    </table>
    {!!sale.discountDetails?.length && <p className="mt-2 break-words text-xs">Offers: {sale.discountDetails.map(item => `${item.name}${item.coupon_code ? ` (${item.coupon_code})` : ""}`).join(" · ")}</p>}
    <section className="receipt-totals mt-3 border-t border-dashed border-border pt-2">
      {row(vatEnabled ? (sale.vatExclusive ? "Subtotal (Excl. VAT)" : "Subtotal (Incl. VAT)") : "Subtotal", money(sale.subtotal))}
      {sale.discount > 0 && row("Discount", `−${money(sale.discount)}`)}
      {vatEnabled && sale.tax > 0 && row(vatLabel, money(sale.tax))}
      {vatEnabled && sale.vatBreakdown && sale.vatBreakdown.length > 1 && <div className="receipt-vat mt-1 border-t border-dashed border-border pt-1 text-[11px]">
        {sale.vatBreakdown.map(group => row(`${VAT_LABELS[group.treatment as keyof typeof VAT_LABELS] ?? group.treatment}${group.rate ? ` ${group.rate}%` : ""}: ${money(group.base)}`, `VAT ${money(group.tax)}`))}
      </div>}
      <div className="receipt-grand mt-2 border-t border-border pt-2 text-base font-bold">{row(settled && !insured ? "Total Paid" : "Total", money(sale.total))}</div>
      {paymentLines(sale, money).map(([label, value]) => <div key={label}>{row(label, value)}</div>)}{!settled && !insured && row("Paid", money(sale.amountPaid ?? sale.total))}
      {!!sale.balanceDue && sale.balanceDue > 0 ? <>{row("Balance due", money(sale.balanceDue))}{sale.dueDate && row("Due date", sale.dueDate)}</> : sale.change > 0 ? row("Change", money(sale.change)) : null}
    </section>
    <footer className="receipt-footer mt-4 border-t border-dashed border-border pt-3 text-center">
      {qr && <figure className="receipt-qr mb-2 flex flex-col items-center gap-1">
        <div className="receipt-qr-code h-24 w-24 bg-white p-1 [&_svg]:h-full [&_svg]:w-full" role="img" aria-label={`QR code for order ${sale.orderId}`} dangerouslySetInnerHTML={{ __html: qr }} />
        <figcaption className="text-[10px] font-medium text-muted">{qrTarget?.caption}</figcaption>
      </figure>}
      <p className="receipt-thanks text-[13px] font-semibold text-foreground">Thank you for shopping with {tenant?.name?.trim() || "us"}!</p>
      {tenant?.phone && <p className="receipt-care mt-1 text-[11px] font-semibold text-muted">Customer Care: {tenant.phone}</p>}
      <p className="receipt-powered mt-3 text-center text-[10px] tracking-wide text-muted">Powered by <strong className="font-semibold text-foreground">Pesaa</strong></p>
    </footer>
  </article>;
}
