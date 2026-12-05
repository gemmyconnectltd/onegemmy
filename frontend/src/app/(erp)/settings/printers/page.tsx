"use client";

import { useState, useSyncExternalStore } from "react";
import { Monitor, Plus, Printer } from "lucide-react";
import { SettingsCard } from "@/components/settings/parts";
import { Button } from "@/components/ui/Button";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Form";
import { PageLoader } from "@/components/ui/PageLoader";
import { TableWrap } from "@/components/ui/Table";
import { PrinterSettingsDrawer } from "@/components/printers/PrinterSettingsDrawer";
import { PrinterSetupWizard } from "@/components/printers/PrinterSetupWizard";
import { useCurrentTenant } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";
import { fmtDateTime } from "@/lib/date";
import { connect, disconnect, jobMessage, send } from "@/lib/printers/manager";
import { useDevicePrinters, useLinkStatus } from "@/lib/printers/receiptJob";
import { buildTestPage } from "@/lib/printers/receiptEscpos";
import { clearLog, printLog, removePrinter, savePrinter, setTerminalName, subscribe, terminalName, type PrintLogEntry, type SavedPrinter } from "@/lib/printers/store";
import { support, type ConnectionKind } from "@/lib/printers/transports";

const CONNECTION: Record<ConnectionKind, string> = { bluetooth: "Bluetooth", serial: "Paired Bluetooth / USB (serial)", usb: "USB", system: "Print dialog" };
const LINK: Record<string, string> = { connected: "Connected", connecting: "Connecting…", disconnected: "Not connected", error: "Problem" };
const JOB: Record<PrintLogEntry["state"], string> = { accepted: "Received by printer", sent: "Sent", sending: "Sending", failed: "Failed" };
const NO_LOG: PrintLogEntry[] = [];
const noop = () => () => {};

function PrinterRow({ tenantId, printer, businessName, onEdit, onRemove }: { tenantId: string; printer: SavedPrinter; businessName?: string; onEdit: () => void; onRemove: () => void }) {
  const link = useLinkStatus(printer.id);
  const [busy, setBusy] = useState<"connect" | "test" | null>(null);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const run = async (what: "connect" | "test") => {
    if (busy) return;
    setBusy(what); setNote(null);
    try {
      if (what === "connect") { await connect(printer, { interactive: true }); setNote({ ok: true, text: "Connected." }); }
      else setNote({ ok: true, text: jobMessage(await send(tenantId, printer, buildTestPage(printer.paper, printer.name, businessName), { reference: "Test print" }), printer.name) });
    } catch (e) { setNote({ ok: false, text: (e as Error).message }); } finally { setBusy(null); }
  };
  const connected = link.state === "connected";
  const tone = connected ? "bg-accent" : link.state === "error" ? "bg-red-500" : link.state === "connecting" ? "bg-amber-500" : "bg-muted/50";
  return (
    <tr className="align-top">
      <td data-label="Printer"><p className="font-semibold text-foreground">{printer.name}{printer.isDefault && <span className="ml-2 rounded-full border border-border px-2 py-0.5 text-[11px] font-medium text-muted">Default</span>}</p><p className="text-xs text-muted">{printer.model} · {printer.paper}</p></td>
      <td data-label="Connection"><p>{CONNECTION[printer.connection]}</p><p className="text-xs text-muted">{printer.deviceName}</p></td>
      <td data-label="Status"><span className="inline-flex items-center gap-1.5"><span className={`h-2 w-2 rounded-full ${tone}`} aria-hidden />{LINK[link.state]}</span>{(note || link.message) && <p role={note && !note.ok ? "alert" : undefined} className={`mt-1 max-w-56 text-xs ${note && !note.ok ? "text-red-600" : "text-muted"}`}>{note?.text ?? link.message}</p>}</td>
      <td data-label="Branch / till"><p>{printer.branchName ?? "Every branch"}</p>{printer.terminal && <p className="text-xs text-muted">{printer.terminal}</p>}</td>
      <td data-label="Last print" className="text-xs text-muted">{printer.lastPrintedAt ? fmtDateTime(printer.lastPrintedAt) : "Never"}{printer.autoPrint && <p>Prints after every sale</p>}</td>
      <td data-label="Actions">
        <div className="flex flex-wrap justify-end gap-1.5">
          {connected ? <Button size="sm" variant="secondary" onClick={() => void disconnect(printer.id)}>Disconnect</Button>
            : <Button size="sm" variant="secondary" loading={busy === "connect"} onClick={() => void run("connect")}>Connect</Button>}
          <Button size="sm" variant="secondary" loading={busy === "test"} loadingLabel="Printing…" onClick={() => void run("test")}>Test print</Button>
          {!printer.isDefault && <Button size="sm" variant="ghost" onClick={() => savePrinter(tenantId, { ...printer, isDefault: true })}>Set as default</Button>}
          <Button size="sm" variant="ghost" onClick={onEdit}>Edit</Button>
          <Button size="sm" variant="destructive" onClick={onRemove}>Remove</Button>
        </div>
      </td>
    </tr>
  );
}

/** Business Settings → Hardware & devices: the receipt printers set up on this device. */
export default function PrintersSettingsPage() {
  const { hasPermission } = useAuth();
  const { data: tenant } = useCurrentTenant();
  const { tenantId, printers } = useDevicePrinters();
  const log = useSyncExternalStore(subscribe, () => tenantId ? printLog(tenantId) : NO_LOG, () => NO_LOG);
  const terminal = useSyncExternalStore(subscribe, terminalName, () => "");
  const mounted = useSyncExternalStore(noop, () => true, () => false);  // browser support is only known in the browser
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<SavedPrinter | null>(null);
  const { confirm, dialog } = useConfirmDialog();

  if (!hasPermission("tenants:update")) return <p role="alert" className="text-sm text-muted">Only people who manage the business settings can set up printers.</p>;
  if (!tenantId) return <PageLoader variant="compact" />;

  const browser = (["bluetooth", "serial", "usb"] as const).map((k) => ({ k, s: support(k) }));
  const remove = (p: SavedPrinter) => confirm({
    title: `Remove ${p.name}?`, message: "Receipts stop printing on it from this device. You can add it again at any time.", confirmLabel: "Remove", danger: true,
    onConfirm: async () => { await disconnect(p.id); removePrinter(tenantId, p.id); },
  });

  return (
    <div className="space-y-4">
      <SettingsCard title="Receipt printers" icon={Printer} description="Thermal receipt printers this device prints to, such as the P58E 58 mm Bluetooth and USB printer. A printer is linked to the browser that connected it, so set it up on each till.">
        <div className="space-y-4 py-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-muted">{mounted && <>This browser: {browser.map(({ k, s }) => `${CONNECTION[k]} ${s.available ? "available" : "not available"}`).join(" · ")}</>}</p>
            <Button onClick={() => setAdding(true)}><Plus size={15} />Add printer</Button>
          </div>
          {printers.length === 0
            ? <div className="rounded-lg border border-dashed border-border p-6 text-center"><Printer size={22} className="mx-auto text-muted" /><p className="mt-2 text-sm font-semibold text-foreground">No printer on this device yet</p><p className="mt-1 text-xs text-muted">Add one to print receipts straight after each sale. Until then, receipts print through the browser&apos;s print dialog.</p></div>
            : <TableWrap mobileLayout="cards"><table className="w-full text-sm">
                <thead><tr><th>Printer</th><th>Connection</th><th>Status</th><th>Branch / till</th><th>Last print</th><th className="text-right">Actions</th></tr></thead>
                <tbody>{printers.map((p) => <PrinterRow key={p.id} tenantId={tenantId} printer={p} businessName={tenant?.name} onEdit={() => setEditing(p)} onRemove={() => remove(p)} />)}</tbody>
              </table></TableWrap>}
        </div>
      </SettingsCard>

      <div className="grid items-start gap-4 lg:grid-cols-2">
        <SettingsCard title="This device" icon={Monitor} description="The till name shown on printers set up here.">
          <div className="py-3"><Input aria-label="Till name" defaultValue={terminal} key={terminal} maxLength={60} placeholder="e.g. Till 1" onBlur={(e) => { if (e.target.value.trim() !== terminal) setTerminalName(e.target.value); }} /></div>
        </SettingsCard>
        <SettingsCard title="Recent print jobs" description="What happened to the last prints from this device. A thermal printer can't report that paper came out, only that it received the receipt.">
          <div className="py-3">
            {log.length === 0 ? <p className="text-xs text-muted">No print jobs yet.</p> : <>
              <ul className="divide-y divide-border text-xs">{log.slice(0, 10).map((j, i) => <li key={`${j.at}-${i}`} className="flex flex-wrap justify-between gap-2 py-2"><span className="min-w-0"><span className="font-semibold text-foreground">{j.reference}</span> on {j.printerName}{j.detail && <span className="block text-red-600">{j.detail}</span>}</span><span className="text-muted">{JOB[j.state]} · {fmtDateTime(j.at)}</span></li>)}</ul>
              <Button size="sm" variant="ghost" className="mt-2" onClick={() => clearLog(tenantId)}>Clear</Button>
            </>}
          </div>
        </SettingsCard>
      </div>

      {adding && <PrinterSetupWizard tenantId={tenantId} businessName={tenant?.name} onClose={() => setAdding(false)} />}
      {editing && <PrinterSettingsDrawer tenantId={tenantId} printer={editing} onClose={() => setEditing(null)} />}
      {dialog}
    </div>
  );
}
