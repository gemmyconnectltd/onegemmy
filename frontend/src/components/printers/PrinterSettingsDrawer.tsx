"use client";

import { useState } from "react";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Input, Select } from "@/components/ui/Form";
import { Toggle } from "@/components/ui/Toggle";
import { SettingRow } from "@/components/settings/parts";
import { useMyBranches } from "@/lib/api/hooks";
import { savePrinter, type SavedPrinter } from "@/lib/printers/store";

/** A printer's preferences. Ordinary choices only; the connection itself is set up by the wizard. */
export function PrinterSettingsDrawer({ tenantId, printer, onClose }: { tenantId: string; printer: SavedPrinter; onClose: () => void }) {
  const branches = useMyBranches().data?.items ?? [];
  const [f, setF] = useState(printer);
  const set = (patch: Partial<SavedPrinter>) => setF((v) => ({ ...v, ...patch }));
  const save = (e: React.FormEvent) => {
    e.preventDefault();
    savePrinter(tenantId, { ...f, name: f.name.trim() || printer.name, terminal: f.terminal.trim(), header: f.header.trim(), footer: f.footer.trim(), branchName: branches.find((b) => b.id === f.branchId)?.name ?? (f.branchId ? f.branchName : null) });
    onClose();
  };
  const toggle = (label: string, hint: string, key: "autoPrint" | "showLogo" | "showCustomer" | "showTax" | "showQr" | "isDefault") =>
    <SettingRow label={label} hint={hint}><Toggle label={label} checked={f[key]} onChange={(v) => set({ [key]: v })} /></SettingRow>;

  return (
    <Drawer open onClose={onClose} side="center" size="lg" title={`${printer.name} settings`} description={`${printer.model} · ${printer.deviceName}`}>
      <form onSubmit={save} className="space-y-5 p-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Printer name"><Input value={f.name} maxLength={40} onChange={(e) => set({ name: e.target.value })} /></Field>
          <Field label="Model"><Input value={f.model} maxLength={40} onChange={(e) => set({ model: e.target.value })} /></Field>
          <Field label="Branch"><Select value={f.branchId ?? ""} onChange={(e) => set({ branchId: e.target.value || null })}><option value="">Every branch</option>{branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
          <Field label="Till"><Input value={f.terminal} maxLength={60} onChange={(e) => set({ terminal: e.target.value })} placeholder="Till 1" /></Field>
          <Field label="Paper width" hint="The P58E takes 58 mm rolls."><Select value={f.paper} onChange={(e) => set({ paper: e.target.value as SavedPrinter["paper"] })}><option value="58mm">58 mm</option><option value="80mm">80 mm</option></Select></Field>
          <Field label="Copies per sale"><Select value={String(f.copies)} onChange={(e) => set({ copies: Number(e.target.value) })}>{[1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}</Select></Field>
          <Field label="Receipt header" hint="Printed under the business details, e.g. opening hours." className="sm:col-span-2"><Input value={f.header} maxLength={120} onChange={(e) => set({ header: e.target.value })} /></Field>
          <Field label="Receipt footer" hint="Replaces the thank-you message when filled in." className="sm:col-span-2"><Input value={f.footer} maxLength={160} onChange={(e) => set({ footer: e.target.value })} placeholder="Thank you for shopping with us!" /></Field>
        </div>
        <div className="divide-y divide-border rounded-lg border border-border px-4">
          {toggle("Print after every sale", "The receipt prints as soon as the sale is saved.", "autoPrint")}
          {toggle("Default printer for this branch", "Used when the cashier doesn't choose one.", "isDefault")}
          {toggle("Business logo", "Printed in black and white at the top.", "showLogo")}
          {toggle("Customer details", "Customer name and TIN.", "showCustomer")}
          {toggle("VAT details", "Only shown when VAT is on for the business.", "showTax")}
          {toggle("QR code with the receipt number", "Some printers can't print QR codes and skip it.", "showQr")}
        </div>
        <FormFooter submitLabel="Save" onCancel={onClose} />
      </form>
    </Drawer>
  );
}
