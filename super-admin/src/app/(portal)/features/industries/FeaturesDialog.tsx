"use client";

import type { IndustryPart } from "@/lib/api/admin";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Toggle } from "@/components/ui/Toggle";

/** The submodules and features of the modules one industry (or kind) uses, each switchable for it. A key in `keys` means
 *  that part is switched off; switching a submodule off covers its features. Changes go to the page's unsaved rules. */
export function FeaturesDialog({ open, onClose, label, keys, modulesOn, parts, onChange }: {
  open: boolean; onClose: () => void; label: string; keys: string[]; modulesOn: (module: string) => boolean;
  parts: IndustryPart[]; onChange: (key: string) => void;
}) {
  const off = new Set(keys);
  const groups = new Map<string, IndustryPart[]>();
  for (const p of parts) if (modulesOn(p.module)) groups.set(p.module, [...(groups.get(p.module) ?? []), p]);
  const offCount = parts.filter((p) => off.has(p.key) && modulesOn(p.module)).length;

  return <Drawer open={open} onClose={onClose} side="center" size="wide" title={`Features for ${label}`}
    description="Switch off what this industry doesn't use. A switched-off feature stays readable, so nothing is lost; it only stops new entries. Businesses change when you update them."
    footer={<div className="flex items-center justify-between gap-3">
      <p className="text-[13px] text-muted">{offCount ? `${offCount} switched off` : "Everything on"}</p>
      <Button onClick={onClose}>Done</Button>
    </div>}>
    {groups.size === 0
      ? <p className="text-sm text-muted">The modules this industry uses have no features that can be switched off.</p>
      : <div className="space-y-4">
        {[...groups.entries()].map(([module, items]) => <section key={module} aria-label={items[0].module_name} className="overflow-hidden rounded-xl border border-border">
          <h3 className="bg-surface px-4 py-2 text-[13px] font-bold text-foreground">{items[0].module_name}</h3>
          <ul className="divide-y divide-border">
            {items.map((p) => {
              const parentOff = !!p.parent && off.has(p.parent);
              const on = !off.has(p.key) && !parentOff;
              return <li key={p.key} className={`flex items-center justify-between gap-3 py-2.5 pr-4 ${p.parent ? "pl-9" : "pl-4"}`}>
                <div className="min-w-0">
                  <p className={`text-[13px] text-foreground ${p.level === "submodule" ? "font-semibold" : ""}`}>{p.name}</p>
                  {(p.description || parentOff) && <p className="text-[12px] text-muted">{parentOff ? "Off with its section" : p.description}</p>}
                </div>
                <Toggle size="sm" checked={on} disabled={parentOff} label={`${p.name} for ${label}`} onChange={() => onChange(p.key)} />
              </li>;
            })}
          </ul>
        </section>)}
      </div>}
  </Drawer>;
}
