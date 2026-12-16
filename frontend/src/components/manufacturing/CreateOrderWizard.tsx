"use client";
import { useState } from "react";
import { AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useBoms, useCompanyUsers, useCreateProductionOrder, useOrderPreview, useWarehouses } from "@/lib/api/hooks";
import { toast } from "@/lib/feedback";
import { errorText, qty, useMoney } from "./workflow";
import { useMfgTerms } from "@/lib/manufacturing/terms";

const STEPS = ["Product", "Production setup", "Materials", "Review"] as const;
const EMPTY = { product_id: "", bom_id: "", quantity: 1, production_warehouse_id: "", responsible_id: "", priority: "normal", start: "", due: "", notes: "" };

/** Guided creation of a work order: the product and its recipe, where and by whom it is made, the materials it needs against what is
 *  free, and the estimated cost. Nothing is reserved or issued here: approval reserves the materials, issuing them is a later step. */
export function CreateOrderWizard({ open, onClose, onCustom }: { open: boolean; onClose: () => void; onCustom: () => void }) {
  const T = useMfgTerms();
  const stepName = (i: number) => i === 0 ? T.word("finished_product") : i === 2 ? T.word("components", true) : STEPS[i];
  const [step, setStep] = useState(0);
  const [f, setF] = useState(EMPTY);
  const [changed, setChanged] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const bomsQ = useBoms(1, 500, { status: "Approved" });
  const warehousesQ = useWarehouses();
  const usersQ = useCompanyUsers({ pageSize: 200, isActive: true });
  const create = useCreateProductionOrder();
  const money = useMoney();
  const previewQ = useOrderPreview(f.product_id && f.quantity > 0 ? { product_id: f.product_id, quantity: f.quantity, bom_id: f.bom_id || null,
    production_warehouse_id: f.production_warehouse_id || null } : null);
  const boms = bomsQ.data?.items ?? [];
  const makeable = [...new Map(boms.filter((b) => b.product_id).map((b) => [b.product_id!, b])).values()];
  const versions = boms.filter((b) => b.product_id === f.product_id);
  const warehouses = warehousesQ.data?.enabled ? warehousesQ.data.items.filter((w) => w.is_active) : [];
  const people = (usersQ.data?.items ?? []) as { id: string; full_name?: string | null; email?: string }[];
  const p = previewQ.data;
  const set = (patch: Partial<typeof EMPTY>) => setF((x) => ({ ...x, ...patch }));
  const reset = () => { setStep(0); setF(EMPTY); setChanged({}); setError(null); };
  const close = () => { reset(); onClose(); };
  const canNext = step === 0 ? !!f.product_id && f.quantity > 0 : step === 1 ? !(f.start && f.due && f.due < f.start) : true;

  const submit = () => {
    setError(null);
    const edited = Object.keys(changed).length > 0;
    create.mutate({
      product_id: f.product_id, quantity: f.quantity, bom_id: f.bom_id || null, priority: f.priority, responsible_id: f.responsible_id || null,
      production_warehouse_id: f.production_warehouse_id || null, scheduled_date: f.start || null, notes: [f.notes.trim(), f.due ? `Expected by ${f.due}` : ""].filter(Boolean).join("\n") || null,
      // Lines are sent only when someone changed a quantity: the server then records the difference from the recipe as a variance.
      items: edited && p ? p.materials.map((m) => ({ product_id: m.product_id, product_name: m.name, unit_of_measure: m.unit,
        quantity_required: Number(changed[m.product_id] ?? (Number(m.required) - Number(m.wastage))), wastage_quantity: Number(m.wastage) })) : [],
    }, {
      onSuccess: (r) => { toast(`${(r as { data?: { order_number?: string } }).data?.order_number ?? "Work order"} created as a draft: submit it for approval when ready`, "success"); close(); },
      onError: (err) => setError(errorText(err, "Couldn't create the work order")),
    });
  };

  return (
    <Drawer open={open} onClose={close} side="center" size="wide" title="New production order" description={`Step ${step + 1} of ${STEPS.length}: ${stepName(step)}`}>
      <div className="space-y-4 p-5">
        <ol className="flex flex-wrap gap-2 text-xs" aria-label="Steps">
          {STEPS.map((s, i) => (
            <li key={s} className={`rounded-full px-3 py-1 ${i === step ? "bg-accent text-white" : i < step ? "bg-surface text-foreground" : "bg-surface text-muted"}`}>{i + 1}. {stepName(i)}</li>
          ))}
        </ol>

        {step === 0 && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label={`${T.word("finished_product")} to make`} required hint={makeable.length ? undefined : `Approve ${T.a("bom")} first`}>
              <Select value={f.product_id} onChange={(e) => { set({ product_id: e.target.value, bom_id: "" }); setChanged({}); }}>
                <option value="">Select {T.a("finished_product")}…</option>
                {makeable.map((b) => <option key={b.product_id!} value={b.product_id!}>{b.product_name}</option>)}
              </Select>
            </Field>
            <Field label="Quantity to make" required><Input type="number" min={1} value={f.quantity} onChange={(e) => { set({ quantity: Number(e.target.value) || 0 }); setChanged({}); }} /></Field>
            {versions.length > 0 && (
              <Field label={`${T.word("bom")} version`} hint={`The approved version is used; the order keeps it even if the ${T.lower("bom")} changes later`}>
                <Select value={f.bom_id} onChange={(e) => set({ bom_id: e.target.value })}>
                  {versions.map((b) => <option key={b.id} value={b.id}>{b.name} v{b.version}</option>)}
                </Select>
              </Field>
            )}
            <p className="text-sm text-muted sm:col-span-2">Making something without {T.a("bom")}? <button type="button" className="font-semibold text-accent hover:underline" onClick={() => { close(); onCustom(); }}>Enter the {T.lower("components", true)} by hand</button>.</p>
          </div>
        )}

        {step === 1 && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {warehouses.length > 1 && (
              <Field label="Production warehouse" hint="Empty: your branch's own warehouse">
                <Select value={f.production_warehouse_id} onChange={(e) => set({ production_warehouse_id: e.target.value })}>
                  <option value="">Branch warehouse</option>
                  {warehouses.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
                </Select>
              </Field>
            )}
            <Field label="Responsible person">
              <Select value={f.responsible_id} onChange={(e) => set({ responsible_id: e.target.value })}>
                <option value="">—</option>
                {people.map((u) => <option key={u.id} value={u.id}>{u.full_name || u.email}</option>)}
              </Select>
            </Field>
            <Field label="Priority">
              <Select value={f.priority} onChange={(e) => set({ priority: e.target.value })}>
                <option value="low">Low</option><option value="normal">Normal</option><option value="high">High</option><option value="urgent">Urgent</option>
              </Select>
            </Field>
            <Field label="Planned start"><Input type="date" value={f.start} onChange={(e) => set({ start: e.target.value })} /></Field>
            <Field label="Expected completion"><Input type="date" value={f.due} onChange={(e) => set({ due: e.target.value })} /></Field>
            <Field label="Instructions and notes" className="sm:col-span-2"><Textarea rows={2} value={f.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
            {f.start && f.due && f.due < f.start && <p role="alert" className="text-sm text-red-600 sm:col-span-2">The completion date is before the start.</p>}
          </div>
        )}

        {step === 2 && (previewQ.isLoading ? <TableState loading /> : !p?.bom ? (
          <p className="text-sm text-muted">This {T.lower("finished_product")} has no approved {T.lower("bom")}.</p>
        ) : (
          <>
            <p className="text-sm text-muted">From {p.bom.name} v{p.bom.version}. Available is what is in stock less what other approved orders hold.
              {p.short_materials > 0 && <span className="font-semibold text-red-600"> {p.short_materials} material(s) short: the order can be created, but approval needs the stock.</span>}</p>
            <TableScroll label={T.word("components", true)}><table className="w-full min-w-[640px]">
              <thead><tr className="text-left"><th className="px-3 py-2">Material</th><th className="px-3 py-2 text-right">Needed</th><th className="px-3 py-2 text-right">In stock</th>
                <th className="px-3 py-2 text-right">Reserved</th><th className="px-3 py-2 text-right">Available</th><th className="px-3 py-2 text-right">Short</th></tr></thead>
              <tbody className="divide-y divide-border">
                {p.materials.map((m) => (
                  <tr key={m.product_id}>
                    <td className="px-3 py-2 text-sm">{m.name}{m.unit ? ` (${m.unit})` : ""}{m.optional && <span className="pesaa-badge pesaa-badge-neutral ml-2">Optional</span>}</td>
                    <td className="px-3 py-2 text-right">
                      <Input type="number" min={0} step="any" className="ml-auto w-24 text-right" aria-label={`Quantity of ${m.name}`}
                        value={changed[m.product_id] ?? String(Number(m.required) - Number(m.wastage))}
                        onChange={(e) => setChanged((c) => ({ ...c, [m.product_id]: e.target.value }))} />
                      {Number(m.wastage) > 0 && <span className="text-xs text-muted">+ {qty(m.wastage)} wastage</span>}
                    </td>
                    <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(m.on_hand)}</td>
                    <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(m.reserved)}</td>
                    <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(m.available)}</td>
                    <td className="px-3 py-2 text-right text-sm tabular-nums">{Number(m.shortage) > 0 ? <span className="pesaa-badge pesaa-badge-error">{qty(m.shortage)}</span> : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table></TableScroll>
            {Object.keys(changed).length > 0 && <p className="text-xs text-muted">Changed quantities are kept as a difference from the {T.lower("bom")} on the order.</p>}
          </>
        ))}

        {step === 3 && (
          <div className="space-y-3 text-sm">
            <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {[[T.word("finished_product"), makeable.find((b) => b.product_id === f.product_id)?.product_name], ["Quantity", qty(f.quantity)], ["Priority", f.priority],
                ["Start", f.start || "—"], ["Expected", f.due || "—"], ["Materials short", String(p?.short_materials ?? 0)]].map(([k, v]) => (
                <div key={k} className="rounded-lg border border-border bg-surface px-3 py-2"><dt className="text-xs text-muted">{k}</dt><dd className="font-semibold">{v}</dd></div>
              ))}
            </dl>
            {p?.estimate && (
              <div className="rounded-lg border border-border p-3">
                <p className="font-semibold text-foreground">Estimated cost <span className="font-normal text-muted">(an estimate: actual cost is recorded as production happens)</span></p>
                <p className="mt-1 text-muted">Materials {money(p.estimate.materials)} · labour {money(p.estimate.labour)} · machines {money(p.estimate.machine)} · overheads {money(p.estimate.overhead)}</p>
                <p className="mt-1 text-foreground">Total {money(p.estimate.total)} · per unit {money(p.estimate.per_unit)}</p>
                <p className="mt-1 text-xs text-muted">Hourly labour and machine rates are added when hours are recorded.</p>
              </div>
            )}
            <p className="text-muted">The order is saved as a draft. Submitting it sends it for approval; approval reserves the materials.</p>
          </div>
        )}

        {error && <p role="alert" className="flex items-center gap-2 text-sm text-red-600"><AlertCircle size={14} aria-hidden /> {error}</p>}
        <div className="flex items-center justify-between gap-2">
          <Button variant="secondary" onClick={() => (step === 0 ? close() : setStep(step - 1))}>{step === 0 ? "Cancel" : "Back"}</Button>
          {step < STEPS.length - 1
            ? <Button onClick={() => setStep(step + 1)} disabled={!canNext}>Next</Button>
            : <Button onClick={submit} loading={create.isPending} loadingLabel="Creating…">Create production order</Button>}
        </div>
      </div>
    </Drawer>
  );
}
