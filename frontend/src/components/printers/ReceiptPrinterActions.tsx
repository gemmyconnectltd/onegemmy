"use client";

import { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, Printer } from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import type { SaleResult } from "@/components/pos/types";
import { jobMessage } from "@/lib/printers/manager";
import { useLinkStatus, useReceiptPrinters, type MoneyFormat } from "@/lib/printers/receiptJob";
import type { JobState } from "@/lib/printers/store";

// Sales already sent to a printer by auto-print in this tab: reopening the receipt never prints it a second time.
const autoPrinted = new Set<string>();

type Job = { state: JobState | "idle"; message?: string };

/** Direct printing on the receipt printer set up for this till. It only ever prints a sale that is already saved, so a
 *  printer problem can't change or repeat the sale: the cashier can retry, choose another printer, or print through
 *  the browser instead. Renders nothing when this device has no printer. */
export function ReceiptPrinterActions({ sale, money, onBrowserPrint, auto = false, canSetUp = false }: {
  sale: SaleResult; money: MoneyFormat; onBrowserPrint: (paper: "58mm" | "80mm") => void; auto?: boolean; canSetUp?: boolean;
}) {
  const { printers, defaultPrinter, print } = useReceiptPrinters();
  const [chosenId, setChosenId] = useState<string | null>(null);
  const printer = printers.find((p) => p.id === chosenId) ?? defaultPrinter;
  const link = useLinkStatus(printer?.id);
  const [job, setJob] = useState<Job>({ state: "idle" });
  const busy = useRef(false);  // a synchronous guard: a double click lands before React disables the button

  const run = async (interactive: boolean) => {
    if (!printer || busy.current) return;
    busy.current = true;
    setJob({ state: "sending", message: jobMessage("sending", printer.name) });
    try {
      const state = await print(printer, sale, money, { interactive });
      setJob({ state, message: jobMessage(state, printer.name) });
    } catch (e) {
      setJob({ state: "failed", message: `${printer.name} couldn't print. ${(e as Error).message}` });
    } finally { busy.current = false; }
  };

  useEffect(() => {
    if (!auto || !printer?.autoPrint || autoPrinted.has(sale.orderId)) return;
    // Started after render; marked only when it starts, so a remount in between doesn't lose the print.
    // No click here, so no device chooser: a printer that needs one shows the Connect hint instead.
    const t = setTimeout(() => { if (autoPrinted.has(sale.orderId)) return; autoPrinted.add(sale.orderId); void run(false); }, 0);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [auto, printer?.id, sale.orderId]);

  if (!printer) {
    return canSetUp ? <p className="text-[11px] text-muted">Have a receipt printer? <Link href="/settings/printers" className="font-semibold text-accent hover:underline">Set it up</Link> to print straight to it.</p> : null;
  }

  const sending = job.state === "sending";
  return (
    <div className="space-y-2 rounded-lg border border-border p-3" aria-live="polite">
      <div className="flex flex-wrap items-center gap-2">
        {printers.length > 1 && (
          <select aria-label="Printer" value={printer.id} onChange={(e) => { setChosenId(e.target.value); setJob({ state: "idle" }); }} disabled={sending}
            className="h-9 min-w-0 flex-1 rounded-lg border border-border bg-card px-2 text-xs text-foreground">
            {printers.map((p) => <option key={p.id} value={p.id}>{p.name}{p.isDefault ? " (default)" : ""}</option>)}
          </select>
        )}
        <Button className={printers.length > 1 ? "" : "w-full"} loading={sending} loadingLabel="Printing…" onClick={() => void run(true)}>
          <Printer size={15} />{job.state === "failed" ? "Try again" : `Print on ${printer.name}`}
        </Button>
      </div>
      {job.state === "idle" && link.state === "error" && <p className="text-[11px] text-muted">{link.message}</p>}
      {(job.state === "sent" || job.state === "accepted") && <p className="flex items-start gap-1.5 text-[11px] text-foreground"><CheckCircle2 size={13} className="mt-px shrink-0 text-accent" />{job.message}</p>}
      {job.state === "failed" && (
        <div role="alert" className="space-y-2">
          <p className="flex items-start gap-1.5 text-[11px] text-red-600"><AlertCircle size={13} className="mt-px shrink-0" />{job.message} The sale is saved.</p>
          <Button size="sm" variant="outline" className="w-full" onClick={() => onBrowserPrint(printer.paper)}>Print with the browser instead</Button>
        </div>
      )}
    </div>
  );
}
