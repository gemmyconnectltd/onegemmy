"use client";
import { useState } from "react";
import { AlertCircle } from "lucide-react";
import { Toggle } from "@/components/ui/Toggle";
import { Field, Select } from "@/components/ui/Form";
import { PageLoader } from "@/components/ui/PageLoader";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { useMfgSettings, useUpdateMfgSettings } from "@/lib/api/hooks";
import type { MfgSwitch } from "@/lib/api/manufacturing";
import { toast } from "@/lib/feedback";
import { errorText } from "@/components/manufacturing/workflow";
import { ShortStockReport } from "@/components/manufacturing/ShortStockReport";

const INDUSTRY_LABEL: Record<string, string> = {
  general: "General manufacturing", water: "Water bottling", food: "Food processing", bakery: "Bakery", furniture: "Furniture",
  cosmetics: "Cosmetics", chemicals: "Chemicals", packaging: "Packaging", agro_processing: "Agricultural processing", assembly: "Assembly",
};

/** How manufacturing works for this business. Every newer workflow starts off, so a business already producing keeps exactly its flow;
 *  switching one off later never changes what was recorded with it. */
export default function ManufacturingSettingsPage() {
  const settingsQ = useMfgSettings();
  const update = useUpdateMfgSettings();
  const { confirm, dialog } = useConfirmDialog();
  const [error, setError] = useState<string | null>(null);
  const data = settingsQ.data;

  if (settingsQ.isLoading) return <PageLoader />;
  if (!data) return <p className="text-sm text-red-600">{errorText(settingsQ.error, "Couldn't load the manufacturing settings")}</p>;

  const save = (patch: Partial<Record<MfgSwitch, boolean>> & { industry?: string }, done: string) => {
    setError(null);
    update.mutate(patch, { onSuccess: () => toast(done, "success"), onError: (err) => setError(errorText(err, "Couldn't save the settings")) });
  };
  const flip = (key: MfgSwitch, label: string, next: boolean) => {
    if (next) { save({ [key]: true }, `${label} switched on`); return; }
    confirm({
      title: `Switch off ${label.toLowerCase()}?`,
      message: "What was already recorded with it stays as it is (stock, batches and journals). Work orders already recorded in runs are finished the same way; new ones use the simpler flow.",
      confirmLabel: "Switch off",
      onConfirm: () => save({ [key]: false }, `${label} switched off`),
    });
  };

  return (
    <div className="space-y-6">
      {dialog}
      <div>
        <h1 className="pesaa-page-title text-foreground">Manufacturing settings</h1>
        <p className="mt-0.5 text-sm text-muted">
          Choose how production works here. Everything below starts off: approve, then complete once, with materials taken at completion.
        </p>
      </div>
      {error && (
        <p role="alert" className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-600">
          <AlertCircle size={15} aria-hidden /> {error}
        </p>
      )}
      {!data.can_change && <p className="text-sm text-muted">Only an owner or administrator can change these settings.</p>}

      <section className="rounded-xl border border-border bg-card p-4 sm:p-5">
        <Field label="Industry" hint="Changes the words and the product fields shown on manufacturing screens (for example Recipe or Parts list) and the suggested quality checks. It never changes your data, switches anything on or off, or changes permissions or accounting.">
          <Select value={data.settings.industry} disabled={!data.can_change || update.isPending}
            onChange={(e) => save({ industry: e.target.value }, "Industry saved")}>
            {data.industries.map((i) => <option key={i} value={i}>{INDUSTRY_LABEL[i] ?? i}</option>)}
          </Select>
        </Field>
      </section>

      <section className="divide-y divide-border rounded-xl border border-border bg-card">
        {data.switches.map((s) => (
          <div key={s.key} className="flex items-start gap-4 p-4 sm:p-5">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-foreground">{s.label}</p>
              <p className="mt-0.5 text-sm text-muted">{s.help}</p>
            </div>
            <Toggle checked={!!data.settings[s.key]} disabled={!data.can_change} loading={update.isPending && update.variables && s.key in update.variables}
              label={s.label} onChange={(next: boolean) => flip(s.key, s.label, next)} />
          </div>
        ))}
      </section>

      {data.settings.refills_allow_short && <ShortStockReport />}
    </div>
  );
}
