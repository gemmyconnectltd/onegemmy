// The receipt as ESC/POS commands for a thermal printer. It prints the same saved sale, in the same order and with the
// same words, as ReceiptDocument (the on-screen and browser-printed receipt): nothing here recalculates a total or a tax.
import type { SaleResult } from "@/components/pos/types";
import { EscPos, type RasterImage, type ThermalPaper } from "./escpos";

export interface ReceiptBusiness {
  name?: string | null; address?: string | null; city?: string | null; country?: string | null;
  phone?: string | null; email?: string | null; tin?: string | null; vat_number?: string | null;
}

export interface ReceiptOptions {
  paper: ThermalPaper;
  money: (value: number) => string;
  dateTime: (value: Date) => string;
  paymentLabel: (method: string) => string;
  receiptTitle: string;            // "Order SO-0102" (from documentWords)
  vatEnabled: boolean;
  vatLabel?: (treatment: string) => string;
  header?: string;
  footer?: string;
  showCustomer?: boolean;
  showTax?: boolean;
  /** Printed as a QR code under the totals, when the printer setting allows it. */
  qrData?: string | null;
  logo?: RasterImage | null;
  branchName?: string | null;
}

export function buildReceipt(sale: SaleResult, business: ReceiptBusiness | undefined, o: ReceiptOptions): Uint8Array {
  const p = new EscPos(o.paper).init();
  const showTax = o.vatEnabled && o.showTax !== false;

  p.align("center");
  if (o.logo) p.image(o.logo).feed(1);
  p.bold(true).size(true, true).para(business?.name?.trim() || "Order", true).size(false, false).bold(false);
  const place = [business?.address, business?.city, business?.country].filter(Boolean).join(", ");
  if (place) p.para(place);
  if (o.branchName) p.para(`Branch: ${o.branchName}`);
  if (business?.phone) p.para(business.phone);
  if (business?.email) p.para(business.email);
  if (business?.tin) p.bold(true).para(`TIN: ${business.tin}`).bold(false);
  if (showTax && business?.vat_number) p.bold(true).para(`VAT No: ${business.vat_number}`).bold(false);
  if (o.header?.trim()) p.feed(1).para(o.header.trim());

  p.feed(1).bold(true).line(o.receiptTitle).bold(false).line(o.dateTime(sale.timestamp));
  p.align("left");
  if (sale.cashierName) p.para(`Cashier: ${sale.cashierName}`);
  if (sale.salespersonName && sale.salespersonName !== sale.cashierName) p.para(`Salesperson: ${sale.salespersonName}`);
  if (o.showCustomer !== false) {
    if (sale.customerName) p.para(`Customer: ${sale.customerName}`);
    if (sale.customerTin) p.para(`Customer TIN: ${sale.customerTin}`);
  }
  p.rule();

  for (const item of sale.items) {
    p.bold(true).para(item.name).bold(false);
    if (item.variant_attributes) p.para(Object.entries(item.variant_attributes).map(([k, v]) => `${k}: ${v}`).join(", "));
    p.pair(`${item.qty} x ${o.money(item.price)}`, o.money(item.price * item.qty - item.discount));
    if (item.discount > 0) p.pair("  Discount", `-${o.money(item.discount)}`);
  }
  if (sale.discountDetails?.length) p.para(`Offers: ${sale.discountDetails.map((d) => `${d.name}${d.coupon_code ? ` (${d.coupon_code})` : ""}`).join(", ")}`);
  p.rule();

  p.pair(showTax ? (sale.vatExclusive ? "Subtotal (excl. VAT)" : "Subtotal (VAT incl.)") : "Subtotal", o.money(sale.subtotal));
  if (sale.discount > 0) p.pair("Discount", `-${o.money(sale.discount)}`);
  if (showTax && sale.tax > 0) p.pair(sale.vatExclusive ? "VAT" : "VAT (included)", o.money(sale.tax));
  if (showTax && sale.vatBreakdown && sale.vatBreakdown.length > 1) {
    for (const g of sale.vatBreakdown) p.pair(`  ${o.vatLabel?.(g.treatment) ?? g.treatment}${g.rate ? ` ${g.rate}%` : ""}`, o.money(g.tax));
  }
  p.rule("=").bold(true).pair("TOTAL", o.money(sale.total)).bold(false).rule("=");
  const tenders = sale.tenders ?? [];
  if (tenders.length > 1) {
    p.pair("Payment", "Split");
    for (const t of tenders) p.pair(`  ${o.paymentLabel(t.method)}`, o.money(t.amount));
  } else p.pair("Payment", o.paymentLabel(tenders[0]?.method ?? sale.payment));
  p.pair("Amount paid", o.money(sale.amountPaid ?? sale.total));
  if (sale.balanceDue && sale.balanceDue > 0) {
    p.bold(true).pair("Balance due", o.money(sale.balanceDue)).bold(false);
    if (sale.dueDate) p.pair("Due date", sale.dueDate);
  } else p.pair("Change", o.money(sale.change));

  p.feed(1).align("center");
  if (o.qrData) p.qr(o.qrData).feed(1);
  p.bold(true).para(o.footer?.trim() || `Thank you for shopping with ${business?.name?.trim() || "us"}!`).bold(false);
  if (!o.footer?.trim()) p.para("We look forward to seeing you again.");
  p.line("Powered by Pesaa");
  return p.feed(4).cut().build();
}

/** A short test page: shows the paper width, alignment and print quality. */
export function buildTestPage(paper: ThermalPaper, printerName: string, businessName?: string | null): Uint8Array {
  const p = new EscPos(paper).init();
  p.align("center").bold(true).size(true, true).para("TEST PRINT", true).size(false, false).bold(false);
  if (businessName) p.para(businessName);
  p.para(`${printerName} - ${paper} paper`).rule();
  p.align("left").line("Left aligned");
  p.align("center").line("Centred");
  p.align("right").line("Right aligned");
  p.align("left").bold(true).line("Bold text").bold(false);
  p.pair("Label", "1,234.00");
  p.line("1234567890".repeat(10).slice(0, p.width));
  p.para("The line above must fill the paper edge to edge, with nothing cut off.");
  p.rule().align("center").para("If you can read this, the printer is ready.");
  return p.feed(4).cut().build();
}
