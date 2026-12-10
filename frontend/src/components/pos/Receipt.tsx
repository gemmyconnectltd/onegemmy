"use client";
import { saleDocument } from "@/lib/documentWords";
import { ShareInvoice } from "@/components/sales/ShareInvoice";
import { Check, Copy, Download, Eye, EyeOff, FileText, Loader2, Printer } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { fmtDateTime } from "@/lib/date";
import { salesApi } from "@/lib/api/sales";
import { printReceipt, type ReceiptPaper } from "@/lib/pos/printReceipt";
import { isIOS, openPdfToPrint } from "@/lib/pos/printPdf";
import type { Tenant } from "@/lib/api";
import type { SaleResult } from "./types";
import { ReceiptDocument, paymentLines } from "./ReceiptDocument";
import { SaleDocumentById } from "@/components/sales/SaleDocumentDrawer";
import { ReceiptPrinterActions } from "@/components/printers/ReceiptPrinterActions";
import { useReceiptPrinters } from "@/lib/printers/receiptJob";
import { useAuth } from "@/lib/auth";

interface ReceiptProps { sale: SaleResult; currencySymbol: string; fmt: (value: number) => string; vatEnabled: boolean; onNewSale: () => void; onClose?: () => void; tenant?: Tenant; }
export function Receipt({ sale, currencySymbol, fmt, vatEnabled, onNewSale, onClose, tenant }: ReceiptProps) {
  const receipt = useRef<HTMLDivElement>(null);
  const [view, setView] = useState(false);
  const { defaultPrinter } = useReceiptPrinters();
  const { hasPermission } = useAuth();
  const [paper, setPaper] = useState<ReceiptPaper>(defaultPrinter?.paper ?? "80mm");
  const [busy, setBusy] = useState<"print" | "pdf" | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [invoice, setInvoice] = useState(false);
  const handlePrint = async (chosen: ReceiptPaper = paper) => {
    if (isIOS() && sale.backendOrderId) {
      if (busy) return;
      setBusy("print"); setError("");
      try { await openPdfToPrint(() => salesApi.receiptFile(sale.backendOrderId!, sale.orderId, chosen)); } catch { setError("Could not open the receipt to print. Please try again."); } finally { setBusy(null); }
      return;
    }
    const document = receipt.current?.querySelector<HTMLElement>("[data-pos-receipt]");
    if (!document || busy) return;
    setBusy("print"); setError("");
    try { await printReceipt(document, chosen); } catch { setError("Printing couldn't start. Please try again."); } finally { setBusy(null); }
  };
  const handlePdf = async () => {
    if (!sale.backendOrderId || busy) return;
    setBusy("pdf"); setError("");
    try { await salesApi.downloadReceiptPdf(sale.backendOrderId, sale.orderId, paper); } catch { setError("Could not download the receipt document. Please try again."); } finally { setBusy(null); }
  };
  const handleCopy = async () => {
    try { await navigator.clipboard.writeText(receipt.current?.textContent ?? ""); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { setError("Could not copy the receipt. You can print or download it instead."); }
  };
  return <div data-pos-confirmation className="bg-card p-5">
    {!view ? <><div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10 text-accent"><Check size={23} /></div><h2 className="text-lg font-semibold text-foreground">{sale.balanceDue ? "Sale completed" : "Payment received"}</h2><p className="mt-1 text-xs text-muted">{sale.orderId} · {fmtDateTime(sale.timestamp)}</p><dl className="my-5 space-y-2 rounded-lg border border-border p-3 text-sm"><div className="flex justify-between gap-3"><dt className="text-muted">Total amount</dt><dd className="font-semibold tabular-nums text-foreground">{currencySymbol} {fmt(sale.total)}</dd></div>{paymentLines(sale, (n) => `${currencySymbol} ${fmt(n)}`).map(([label, value]) => <div key={label} className="flex justify-between gap-3"><dt className="text-muted">{label === "Payment Method" ? "Payment method" : label.trim()}</dt><dd className="font-medium tabular-nums text-foreground">{value}</dd></div>)}{!!sale.balanceDue && <div className="flex justify-between gap-3"><dt className="text-muted">Outstanding</dt><dd className="font-medium tabular-nums text-foreground">{currencySymbol} {fmt(sale.balanceDue)}</dd></div>}</dl></> : <div className="mb-3 flex items-center justify-between"><h2 className="text-base font-semibold">Order</h2><Button size="sm" variant="ghost" onClick={() => setView(false)}>Back</Button></div>}
    <div ref={receipt} className={view ? "mb-4 max-h-[50dvh] overflow-y-auto rounded-lg border border-border" : "hidden"} aria-hidden={!view}><ReceiptDocument sale={sale} tenant={tenant} currencySymbol={currencySymbol} fmt={fmt} vatEnabled={vatEnabled} /></div>
    <div className="mb-3 flex items-center justify-between gap-3 text-xs"><label htmlFor="receipt-paper" className="text-muted">Print paper</label><select id="receipt-paper" value={paper} onChange={event => setPaper(event.target.value as ReceiptPaper)} className="h-8 rounded-lg border border-border bg-card px-2 text-foreground"><option value="58mm">58mm thermal</option><option value="80mm">80mm thermal</option><option value="A4">A4</option></select></div>
    {error && <p role="alert" className="mb-3 text-xs text-red-600">{error}</p>}
    {!!sale.balanceDue && sale.balanceDue > 0 && sale.customerId && <Link href={`/customers/${sale.customerId}`} className="mb-2 block"><Button variant="outline" className="w-full">View {sale.customerName || "customer"}&apos;s debt</Button></Link>}
    <div className="mb-2"><ReceiptPrinterActions sale={sale} money={{ currencySymbol, fmt, vatEnabled }} auto canSetUp={hasPermission("tenants:update")} onBrowserPrint={(p) => { setPaper(p); void handlePrint(p); }} /></div>
    <Button onClick={onNewSale} className="w-full">New Sale</Button>
    {/* Most used first: print or share the receipt; then the A4 document and its PDF; then the small extras. */}
    <div className="mt-2 grid grid-cols-2 gap-2">
      <Button variant="secondary" className="w-full" disabled={!!busy} onClick={() => void handlePrint()}>{busy === "print" ? <Loader2 size={15} className="animate-spin" /> : <Printer size={15} />}Print receipt</Button>
      {sale.backendOrderId
        ? <ShareInvoice document="receipt" paper={paper} label="Share receipt" className="w-full" orderId={sale.backendOrderId} orderNumber={sale.orderId} customerName={sale.customerName} />
        : <Button variant="secondary" className="w-full" onClick={handleCopy}>{copied ? <Check size={15} /> : <Copy size={15} />}{copied ? "Copied" : "Copy receipt"}</Button>}
    </div>
    {sale.backendOrderId && <div className="mt-2 grid grid-cols-2 gap-2">
      <Button variant="outline" className="w-full" onClick={() => setInvoice(true)}><FileText size={15} />View {saleDocument(sale.orderId).title.toLowerCase()} (A4)</Button>
      <Button variant="outline" className="w-full" disabled={!!busy} onClick={handlePdf}>{busy === "pdf" ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />}Receipt PDF</Button>
    </div>}
    <div className="mt-2 flex items-center justify-between gap-2 border-t border-border pt-2">
      <Button size="sm" variant="ghost" onClick={() => setView(value => !value)}>{view ? <EyeOff size={14} /> : <Eye size={14} />}{view ? "Hide receipt" : "Preview receipt"}</Button>
      {sale.backendOrderId && <Button size="sm" variant="ghost" onClick={handleCopy}>{copied ? <Check size={14} /> : <Copy size={14} />}{copied ? "Copied" : "Copy"}</Button>}
      {onClose && <Button size="sm" variant="ghost" onClick={onClose}>Close</Button>}
    </div>
  {invoice && sale.backendOrderId && <SaleDocumentById orderId={sale.backendOrderId} onClose={() => setInvoice(false)} />}</div>;
}
