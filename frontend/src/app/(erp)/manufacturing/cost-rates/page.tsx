"use client";
import { useState } from "react";
import { AlertCircle, Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Input, Select } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";
import { useAuth } from "@/lib/auth";
import { useCostRates, useSaveCostRate, useWorkCentres } from "@/lib/api/hooks";
import type { ApiCostRate } from "@/lib/api/manufacturing";
import { toast } from "@/lib/feedback";
import { WorkflowOff, errorText, useMfgFlags, useMoney } from "@/components/manufacturing/workflow";

const BASIS: Record<ApiCostRate["basis"], string> = {
  per_hour: "Per hour (entered with each run)", per_unit: "Per unit produced", per_order: "Per work order", percent_of_material: "% of material cost",
};
const KIND: Record<ApiCostRate["kind"], string> = { labour: "Labour", machine: "Machine", overhead: "Overhead" };
const EMPTY = { kind: "labour" as ApiCostRate["kind"], name: "", basis: "per_hour" as ApiCostRate["basis"], rate: "", work_centre_id: "", auto_apply: false, is_active: true };

/** Labour, machine and overhead rates absorbed into what each production run costs. A changed rate applies from the next run. */
export default function CostRatesPage() {
  const { on, loading } = useMfgFlags();
  const { hasPermission } = useAuth();
  const enabled = on("conversion_costing");
  const ratesQ = useCostRates({ enabled });
  const centresQ = useWorkCentres(true, { enabled: enabled && on("scheduling") });
  const save = useSaveCostRate();
  const money = useMoney();
  const [editing, setEditing] = useState<ApiCostRate | "new" | null>(null);
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const canEdit = hasPermission("costing:update");

  if (!loading && !enabled) {
    return <WorkflowOff name="Labour, machine and overhead costs" help="Add labour, machine and overhead costs to each output from rates you set." />;
  }
  const open = (r: ApiCostRate | "new") => {
    setError(null);
    setForm(r === "new" ? EMPTY : { kind: r.kind, name: r.name, basis: r.basis, rate: String(Number(r.rate)), work_centre_id: r.work_centre_id ?? "",
      auto_apply: r.auto_apply, is_active: r.is_active });
    setEditing(r);
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    save.mutate({ id: editing === "new" ? undefined : editing?.id, data: { kind: form.kind, name: form.name.trim(), basis: form.basis, rate: Number(form.rate),
      work_centre_id: form.work_centre_id || null, auto_apply: form.basis === "per_hour" ? false : form.auto_apply, is_active: form.is_active } }, {
      onSuccess: () => { toast("Cost rate saved", "success"); setEditing(null); },
      onError: (err) => setError(errorText(err, "Couldn't save the rate")),
    });
  };
  const rates = ratesQ.data ?? [];

  return (
    <div className="space-y-6">
      <div className="pesaa-responsive-toolbar flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="pesaa-page-title text-foreground">Cost rates</h1>
          <p className="mt-0.5 text-sm text-muted">Labour, machine and overhead costs added to each production run. Wages and bills are still booked as expenses when paid.</p>
        </div>
        {canEdit && <Button onClick={() => open("new")}><Plus size={15} aria-hidden /> New rate</Button>}
      </div>
      <div className="overflow-hidden rounded-xl border border-border bg-card">
        {ratesQ.isLoading || (ratesQ.isError && !ratesQ.data) ? (
          <TableState loading={ratesQ.isLoading} error={ratesQ.isError ? ratesQ.error : undefined} onRetry={() => void ratesQ.refetch()} />
        ) : rates.length === 0 ? (
          <TableState empty title="No cost rates yet" hint="Add a labour rate per hour, a machine rate, or an overhead per unit." />
        ) : (
          <TableScroll mobileLayout="cards" label="Cost rates"><table className="w-full min-w-[640px]">
            <thead><tr className="text-left"><th className="px-4 py-3">Name</th><th className="px-4 py-3">Type</th><th className="px-4 py-3">Basis</th>
              <th className="px-4 py-3 text-right">Rate</th><th className="px-4 py-3">Applied</th><th className="px-4 py-3" /></tr></thead>
            <tbody className="divide-y divide-border">
              {rates.map((r) => (
                <tr key={r.id} className={r.is_active ? "" : "opacity-60"}>
                  <td className="px-4 py-3 text-sm font-medium">{r.name}</td>
                  <td className="px-4 py-3 text-sm">{KIND[r.kind]}</td>
                  <td className="px-4 py-3 text-sm">{BASIS[r.basis]}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{r.basis === "percent_of_material" ? `${Number(r.rate)}%` : money(r.rate)}</td>
                  <td className="px-4 py-3 text-sm">{!r.is_active ? "Inactive" : r.auto_apply ? "Every run" : "When entered"}</td>
                  <td className="px-4 py-3 text-right">{canEdit && <Button size="sm" variant="secondary" onClick={() => open(r)}>Edit</Button>}</td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div>

      <Drawer open={!!editing} onClose={() => setEditing(null)} side="center" size="lg" title={editing === "new" ? "New cost rate" : "Edit cost rate"}
        description="Runs already recorded keep the amounts they posted.">
        <form onSubmit={submit} className="space-y-4 p-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Name" required><Input required maxLength={120} value={form.name} placeholder="e.g. Line operator, Oven power"
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} /></Field>
            <Field label="Type" required>
              <Select value={form.kind} onChange={(e) => setForm((f) => ({ ...f, kind: e.target.value as ApiCostRate["kind"] }))}>
                {Object.entries(KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </Select>
            </Field>
            <Field label="Basis" required>
              <Select value={form.basis} onChange={(e) => setForm((f) => ({ ...f, basis: e.target.value as ApiCostRate["basis"] }))}>
                {Object.entries(BASIS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </Select>
            </Field>
            <Field label={form.basis === "percent_of_material" ? "Percentage" : "Rate"} required>
              <Input required type="number" min={0} step="any" value={form.rate} onChange={(e) => setForm((f) => ({ ...f, rate: e.target.value }))} />
            </Field>
            {on("scheduling") && (
              <Field label="Work centre" hint="Only for runs on this work centre (optional)">
                <Select value={form.work_centre_id} onChange={(e) => setForm((f) => ({ ...f, work_centre_id: e.target.value }))}>
                  <option value="">Any</option>
                  {(centresQ.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </Select>
              </Field>
            )}
          </div>
          {form.basis !== "per_hour" && (
            <div className="flex items-center gap-3">
              <Toggle checked={form.auto_apply} onChange={(v) => setForm((f) => ({ ...f, auto_apply: v }))} label="Add to every run automatically" />
              <span className="text-sm text-foreground">Add to every run automatically</span>
            </div>
          )}
          {editing !== "new" && (
            <div className="flex items-center gap-3">
              <Toggle checked={form.is_active} onChange={(v) => setForm((f) => ({ ...f, is_active: v }))} label="Active" />
              <span className="text-sm text-foreground">Active</span>
            </div>
          )}
          {error && <p role="alert" className="flex items-center gap-2 text-sm text-red-600"><AlertCircle size={14} aria-hidden /> {error}</p>}
          <FormFooter submitLabel="Save rate" busy={save.isPending} onCancel={() => setEditing(null)} disabled={!form.name.trim() || form.rate === ""} />
        </form>
      </Drawer>
    </div>
  );
}
