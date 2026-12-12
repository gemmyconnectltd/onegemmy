"use client";

import { useState, type FormEvent } from "react";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Select, FormFooter } from "@/components/ui/Form";
import { Toggle } from "@/components/ui/Toggle";
import type { AdminTenant, SalespersonRules } from "@/lib/api/admin";

export const SALESPERSON_LEVELS: { level: number; label: string; hint: string }[] = [
  { level: 0, label: "Owner", hint: "The business owner" },
  { level: 1, label: "Administrator / general manager", hint: "Admin and General Manager roles" },
  { level: 2, label: "Branch managers", hint: "Roles named Branch manager" },
  { level: 3, label: "Other managers", hint: "Sales, accounting, HR managers, or anyone who approves sales" },
  { level: 4, label: "Supervisors", hint: "Roles named Supervisor" },
  { level: 5, label: "Everyone else", hint: "Cashiers and other staff" },
];

const DEFAULT_RULES: SalespersonRules = { who_picks: "permission", listed: "owner_and_below", creditable_levels: [0, 1, 2, 3, 4, 5] };

export const WHO_PICKS: Record<SalespersonRules["who_picks"], string> = {
  permission: "The owner and people given “Choose the salesperson”",
  managers: "The owner and managers",
  owner: "The owner only",
};

export const LISTED: Record<SalespersonRules["listed"], string> = {
  owner_and_below: "The owner, and people at their level or below",
  below: "Only people at their level or below",
  everyone: "Everyone in the business",
};

/** One-line summary of a business's salesperson setting, for the switch row. */
export function salespersonSummary(tenant: AdminTenant): string {
  if (!tenant.pos_salesperson_picker) return "Off";
  const r = tenant.pos_salesperson_rules ?? DEFAULT_RULES;
  const who = r.who_picks === "owner" ? "owner picks" : r.who_picks === "managers" ? "managers pick" : "by permission";
  return `On · ${who}`;
}

/** Pesaa's full control of the POS salesperson picker for one business: on/off, who picks, who is listed, which levels may be credited. */
export function SalespersonSettings({ tenant, open, onClose, saving, onSave }: {
  tenant: AdminTenant;
  open: boolean;
  onClose: () => void;
  saving: boolean;
  onSave: (data: { pos_salesperson_picker: boolean; pos_salesperson_rules: SalespersonRules }) => void;
}) {
  const initial = { on: !!tenant.pos_salesperson_picker, rules: { ...DEFAULT_RULES, ...(tenant.pos_salesperson_rules ?? {}) } };
  const [on, setOn] = useState(initial.on);
  const [rules, setRules] = useState<SalespersonRules>(initial.rules);
  const dirty = on !== initial.on || JSON.stringify(rules) !== JSON.stringify(initial.rules);
  const toggleLevel = (level: number) => setRules((r) => ({
    ...r,
    creditable_levels: r.creditable_levels.includes(level) ? r.creditable_levels.filter((l) => l !== level) : [...r.creditable_levels, level].sort(),
  }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSave({ pos_salesperson_picker: on, pos_salesperson_rules: rules });
  };

  return (
    <Drawer open={open} onClose={onClose} side="center" size="wide" dirty={dirty} title="POS salesperson"
      description={`Who can credit a sale at ${tenant.name}'s till to someone else, and whom they can choose.`}>
      <form onSubmit={submit} className="space-y-5">
        <div className="flex items-start gap-3 rounded-xl border border-border bg-surface px-4 py-3">
          <Toggle checked={on} onChange={() => setOn(!on)} size="md" label={on ? "Switch off choosing the salesperson" : "Switch on choosing the salesperson"} />
          <div>
            <p className="text-sm font-medium text-foreground">Choosing the salesperson {on ? "is on" : "is off"}</p>
            <p className="text-[12px] text-muted">{on ? "The till shows a Salesperson picker to the people allowed below." : "Every POS sale is credited to the person who rings it up. Past sales keep their salesperson."}</p>
          </div>
        </div>

        <fieldset disabled={!on} className={`space-y-5 ${on ? "" : "opacity-60"}`}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Who can choose the salesperson" hint="Everyone else always sells as themselves.">
              <Select value={rules.who_picks} onChange={(e) => setRules({ ...rules, who_picks: e.target.value as SalespersonRules["who_picks"] })}>
                {Object.entries(WHO_PICKS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </Select>
            </Field>
            <Field label="Who they see in the list" hint="The owner always sees everyone. People always see themselves.">
              <Select value={rules.listed} onChange={(e) => setRules({ ...rules, listed: e.target.value as SalespersonRules["listed"] })}>
                {Object.entries(LISTED).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </Select>
            </Field>
          </div>

          <div>
            <p className="text-[13px] font-medium text-foreground">Who can be credited with a sale</p>
            <p className="mb-2 text-[11px] text-muted">Only people at the ticked levels appear in the list. Whoever rings up a sale can always keep it as their own.</p>
            <div className="grid gap-2 sm:grid-cols-2">
              {SALESPERSON_LEVELS.map(({ level, label, hint }) => (
                <label key={level} className="flex cursor-pointer items-start gap-2 rounded-lg border border-border px-3 py-2 text-[13px] hover:bg-surface">
                  <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[var(--primary)]" checked={rules.creditable_levels.includes(level)} onChange={() => toggleLevel(level)} />
                  <span><span className="font-medium text-foreground">{label}</span><span className="block text-[11px] text-muted">{hint}</span></span>
                </label>
              ))}
            </div>
          </div>
        </fieldset>

        <p className="text-[12px] text-muted">The server checks these rules on every sale and every salesperson change, and the change is recorded in the audit log.</p>
        <FormFooter onCancel={onClose} disabled={saving || !dirty} submitLabel={saving ? "Saving…" : "Save"} />
      </form>
    </Drawer>
  );
}
