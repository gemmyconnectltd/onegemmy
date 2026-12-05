"use client";

import { useState } from "react";
import { Bluetooth, Cable, CheckCircle2, Plug, Usb } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select } from "@/components/ui/Form";
import { useMyBranches } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";
import { attach, choose, disconnect, send } from "@/lib/printers/manager";
import { buildTestPage } from "@/lib/printers/receiptEscpos";
import { PRINTER_DEFAULTS, newPrinterId, savePrinter, setTerminalName, terminalName, type SavedPrinter } from "@/lib/printers/store";
import { support, type ConnectionKind, type Picked } from "@/lib/printers/transports";

type DirectKind = Exclude<ConnectionKind, "system">;

const OPTIONS: { kind: DirectKind; icon: typeof Bluetooth; title: string; body: string }[] = [
  { kind: "bluetooth", icon: Bluetooth, title: "Bluetooth", body: "Turn the printer on and keep it close. Works on Android phones and tablets and on computers with Bluetooth." },
  { kind: "serial", icon: Cable, title: "Paired Bluetooth or USB cable (computer)", body: "Pair the printer in the computer's Bluetooth settings first, or plug in its USB cable. Then choose its port." },
  { kind: "usb", icon: Usb, title: "USB, direct", body: "For a USB printer the computer hasn't installed. On Windows, use the option above or the print dialog." },
];

const STEPS = ["Connect", "Choose printer", "Test print"];

/** Three steps: how it is connected, which printer, and a test print the person confirms before it is saved. */
export function PrinterSetupWizard({ tenantId, businessName, onClose }: { tenantId: string; businessName?: string | null; onClose: () => void }) {
  const { activeBranchId } = useAuth();
  const branches = useMyBranches().data?.items ?? [];
  const [step, setStep] = useState(0);
  const [kind, setKind] = useState<DirectKind | null>(null);
  const [picked, setPicked] = useState<Picked | null>(null);
  const [id] = useState(newPrinterId);
  const [name, setName] = useState("P58E");
  const [branchId, setBranchId] = useState<string>(activeBranchId ?? "");
  const [terminal, setTerminal] = useState(terminalName);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tested, setTested] = useState<"sent" | "accepted" | null>(null);

  const draft = (): SavedPrinter => ({
    ...PRINTER_DEFAULTS, id, name: name.trim() || "Receipt printer", connection: kind!, deviceKey: picked!.deviceKey, deviceName: picked!.deviceName,
    branchId: branchId || null, branchName: branches.find((b) => b.id === branchId)?.name ?? null, terminal: terminal.trim(), createdAt: new Date().toISOString(),
  });

  const search = async () => {
    if (!kind || busy) return;
    setBusy(true); setError(null);
    try {
      const result = await choose(kind);
      if (result) { setPicked(result); attach(id, result.transport); }
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  const testPrint = async () => {
    if (!picked || busy) return;
    setBusy(true); setError(null); setTested(null);
    try {
      const state = await send(tenantId, draft(), buildTestPage("58mm", name.trim() || "Receipt printer", businessName), { reference: "Test print" });
      setTested(state === "accepted" ? "accepted" : "sent");
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  const finish = () => {
    savePrinter(tenantId, draft());
    if (terminal.trim()) setTerminalName(terminal);
    onClose();
  };
  const cancel = () => { if (picked) void disconnect(id); onClose(); };

  return (
    <Drawer open onClose={cancel} side="center" size="lg" title="Add a receipt printer" description={`Step ${step + 1} of 3: ${STEPS[step]}`}
      footer={<div className="flex flex-wrap justify-end gap-2">
        {step > 0 && <Button variant="secondary" disabled={busy} onClick={() => { setStep(step - 1); setError(null); }}>Back</Button>}
        {step === 0 && <Button disabled={!kind} onClick={() => setStep(1)}>Continue</Button>}
        {step === 1 && <Button disabled={!picked || busy} onClick={() => { setStep(2); setError(null); }}>Continue</Button>}
        {step === 2 && <Button disabled={!tested || busy} onClick={finish}>It printed correctly. Save printer</Button>}
      </div>}>
      <div className="space-y-4 p-5">
        <ol className="flex gap-2" aria-label="Setup steps">
          {STEPS.map((s, i) => <li key={s} aria-current={i === step ? "step" : undefined} className={`h-1 flex-1 rounded-full ${i <= step ? "bg-accent" : "bg-border"}`}><span className="sr-only">{s}</span></li>)}
        </ol>

        {step === 0 && (
          <div role="radiogroup" aria-label="How is the printer connected?" className="space-y-2">
            {OPTIONS.map((o) => {
              const s = support(o.kind);
              const Icon = o.icon;
              return (
                <button key={o.kind} type="button" role="radio" aria-checked={kind === o.kind} disabled={!s.available} onClick={() => setKind(o.kind)}
                  className={`flex w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${kind === o.kind ? "border-accent bg-accent/5" : "border-border hover:border-foreground/20"}`}>
                  <Icon size={18} className="mt-0.5 shrink-0 text-accent" />
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold text-foreground">{o.title}</span>
                    <span className="block text-xs text-muted">{s.available ? o.body : s.reason}</span>
                  </span>
                </button>
              );
            })}
            <div className="flex items-start gap-3 rounded-lg border border-dashed border-border p-3">
              <Plug size={18} className="mt-0.5 shrink-0 text-muted" />
              <p className="text-xs text-muted"><span className="font-semibold text-foreground">Any other printer:</span> install it in the computer&apos;s printer settings. After a sale, choose <strong>Print receipt</strong> with <strong>58mm thermal</strong> paper. Nothing to set up here.</p>
            </div>
          </div>
        )}

        {step === 1 && (
          <div className="space-y-4">
            <div className="rounded-lg border border-border p-4">
              {picked
                ? <p className="flex items-center gap-2 text-sm text-foreground"><CheckCircle2 size={16} className="text-accent" />Connected to <strong>{picked.deviceName}</strong></p>
                : <p className="text-sm text-muted">{kind === "bluetooth" ? "Turn the P58E on (hold the power button until the light comes on). The browser lists the printers it finds; choose yours." : kind === "serial" ? "The browser lists the serial ports. A paired Bluetooth printer usually has its name or \"Bluetooth\" in it; a USB one shows its maker." : "The browser lists the USB devices. Choose the printer."}</p>}
              <Button className="mt-3" variant={picked ? "secondary" : "default"} loading={busy} loadingLabel="Connecting…" onClick={() => void search()}>{picked ? "Choose another printer" : "Search for printers"}</Button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Printer name" hint="As cashiers will see it."><Input value={name} maxLength={40} onChange={(e) => setName(e.target.value)} /></Field>
              <Field label="Branch"><Select value={branchId} onChange={(e) => setBranchId(e.target.value)}><option value="">Every branch</option>{branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
              <Field label="This till" hint="Optional, e.g. Till 1 or Front counter." className="sm:col-span-2"><Input value={terminal} maxLength={60} onChange={(e) => setTerminal(e.target.value)} placeholder="Till 1" /></Field>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-3">
            <p className="text-sm text-foreground">Print a test page and check it: text left, centred and right; the numbers line reaching both edges with nothing cut off; dark, readable print.</p>
            <Button loading={busy} loadingLabel="Printing…" onClick={() => void testPrint()}>{tested ? "Print again" : "Print a test page"}</Button>
            {tested && <p className="text-xs text-muted">{tested === "accepted" ? "The printer received the test page." : "The test page was sent."} Did it come out correctly?</p>}
            <details className="rounded-lg border border-border p-3 text-xs text-muted">
              <summary className="cursor-pointer font-semibold text-foreground">Nothing printed, or it looks wrong?</summary>
              <ul className="mt-2 list-disc space-y-1 pl-4">
                <li>Paper in, shiny side facing the print head, lid closed.</li>
                <li>Battery charged: plug it into 5V USB; a low battery prints faint or not at all.</li>
                <li>Faint or blank paper: the roll may be in backwards, or it isn&apos;t thermal paper.</li>
                <li>Strange characters: the printer isn&apos;t in ESC/POS mode. Hold FEED while turning it on to print its own settings page.</li>
              </ul>
            </details>
          </div>
        )}

        {error && <p role="alert" className="text-xs text-red-600">{error}</p>}
      </div>
    </Drawer>
  );
}
