"use client";
import { TableScroll } from "@/components/ui/TableScroll";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import type { AccessModule, PermissionGroup } from "@/lib/api/access";
import { STATUS_LABEL, moduleUse, type Tone } from "@/lib/accessView";

const TONE: Record<Tone, string> = {
  green: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  slate: "bg-surface text-muted border border-border",
  amber: "bg-amber-500/10 text-amber-700 dark:text-amber-400",
  red: "bg-red-500/10 text-red-700 dark:text-red-400",
};

export function Pill({ tone = "slate", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={cn("inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold", TONE[tone])}>{children}</span>;
}

export const USER_TABS = [
  { label: "People", href: "/settings/users" },
] as const;

/** The tab strip shared by the People and Roles pages. Detail pages (one person, one role) show their own header instead. */
export function UsersTabs() {
  const pathname = usePathname();
  if (USER_TABS.length < 2 || !USER_TABS.some((t) => t.href === pathname)) return null;
  return (
    <nav aria-label="Users" className="no-scrollbar mb-5 flex overflow-x-auto border-b border-border">
      {USER_TABS.map((t) => {
        const on = t.href === pathname;
        return <Link key={t.href} href={t.href} aria-current={on ? "page" : undefined} className={cn("whitespace-nowrap border-b-2 px-3.5 py-3 text-[13px] font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-accent", on ? "border-accent text-accent" : "border-transparent text-muted hover:border-border hover:text-foreground")}>{t.label}</Link>;
      })}
    </nav>
  );
}

export function ModuleUsePill({ module: m }: { module: AccessModule }) {
  const use = moduleUse(m);
  return <Pill tone={use.tone}>{use.label}</Pill>;
}

export function Back({ href, children }: { href: string; children: ReactNode }) {
  return <Link href={href} className="mb-2 inline-block text-[12px] font-semibold text-muted hover:text-foreground">← {children}</Link>;
}

const STANDARD: Record<string, string> = { read: "View", create: "Create", update: "Update", delete: "Delete", approve: "Approve" };

/** The permission matrix: one row per resource, one column per standard action, and a "More" column for every other permission the
 *  catalogue has (apply discounts at checkout, coupons ...). A cell whose permission means something specific says so ("Sell on credit").
 *  Read-only unless `onToggle` is given. */
const cellsOf = (groups: PermissionGroup[]) => groups.flatMap((g) => g.resources.flatMap((r) => Object.values(r.actions)));

export function PermissionMatrix({ groups, onToggle, isOn, onSetMany }: { groups: PermissionGroup[]; onToggle?: (id: string, granted: boolean) => void; isOn?: (id: string, stored: boolean) => boolean; onSetMany?: (ids: string[], granted: boolean) => void }) {
  const on = (c: { id: string; granted: boolean }) => (isOn ? isOn(c.id, c.granted) : c.granted);
  // "All / None" for a whole module, and for the whole role, so a role can be set up or cleaned in one go.
  const bulk = (scope: PermissionGroup[], label: string) => {
    if (!onSetMany) return null;
    const cells = cellsOf(scope), count = cells.filter(on).length;
    return <span className="ml-auto inline-flex items-center gap-1 text-[12px]">
      <span className="mr-1 text-muted">{count} of {cells.length}</span>
      <button type="button" className="rounded-md px-2 py-1 font-semibold text-accent hover:bg-primary/10 disabled:text-muted disabled:hover:bg-transparent" disabled={count === cells.length} onClick={() => onSetMany(cells.map((c) => c.id), true)} aria-label={`Allow everything in ${label}`}>All</button>
      <button type="button" className="rounded-md px-2 py-1 font-semibold text-muted hover:bg-surface hover:text-foreground disabled:hover:bg-transparent" disabled={count === 0} onClick={() => onSetMany(cells.map((c) => c.id), false)} aria-label={`Allow nothing in ${label}`}>None</button>
    </span>;
  };
  const actions = Object.keys(STANDARD).filter((a) => groups.some((g) => g.resources.some((r) => r.actions[a])));
  const label = (a: string) => STANDARD[a] ?? a;
  const extras = (r: PermissionGroup["resources"][number]) => Object.entries(r.actions).filter(([a]) => !(a in STANDARD));
  const anyExtra = groups.some((g) => g.resources.some((r) => extras(r).length));
  const control = (cell: PermissionGroup["resources"][number]["actions"][string], resource: string) => {
    const checked = on(cell);
    return onToggle
      ? <input type="checkbox" className="h-4 w-4 accent-[var(--accent)]" checked={checked} onChange={(e) => onToggle(cell.id, e.target.checked)} aria-label={`${cell.label} ${resource}`} />
      : <span aria-label={checked ? "Allowed" : "Not allowed"} className={checked ? "font-bold text-emerald-600" : "text-muted"}>{checked ? "✓" : "—"}</span>;
  };
  return (
    <div className="space-y-4">
      {onSetMany && <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-card px-4 py-3"><span className="text-sm font-semibold text-foreground">Every module</span>{bulk(groups, "every module")}</div>}
      {groups.map((g) => (
        <section key={g.module} className="overflow-hidden rounded-xl border border-border bg-card">
          <header className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
            <h3 className="text-sm font-bold text-foreground">{g.name}</h3>
            {g.status && g.status !== "enabled" && <Pill tone={g.status === "available" ? "slate" : g.status === "restricted" ? "red" : "amber"}>{STATUS_LABEL[g.status]}</Pill>}
            {g.status && g.status !== "enabled" && <span className="text-[12px] text-muted">Permissions are kept but don&apos;t apply while the module is {g.status === "available" ? "turned off" : "unavailable"}.</span>}
            {bulk([g], g.name)}
          </header>
          <div className="overflow-x-auto">
            <TableScroll label="Permission matrix"><table className="w-full min-w-[480px] text-left text-sm">
              <thead><tr className="border-b border-border text-[12px] text-muted"><th scope="col" className="px-4 py-2 font-semibold">Area</th>{actions.map((a) => <th key={a} scope="col" className="px-3 py-2 text-center font-semibold">{label(a)}</th>)}{anyExtra && <th scope="col" className="px-3 py-2 font-semibold">More</th>}</tr></thead>
              <tbody className="divide-y divide-border">
                {g.resources.map((r) => (
                  <tr key={r.resource}>
                    <th scope="row" className="px-4 py-2 font-medium text-foreground">{r.label}</th>
                    {actions.map((a) => {
                      const cell = r.actions[a];
                      if (!cell) return <td key={a} className="px-3 py-2 text-center text-muted" aria-label="Not available">—</td>;
                      return (
                        <td key={a} className="px-3 py-2 text-center">
                          <span className="inline-flex flex-col items-center gap-0.5">{control(cell, r.label)}{cell.label !== STANDARD[a] && <span className="text-[11px] font-semibold leading-tight text-foreground">{cell.label}</span>}</span>
                        </td>
                      );
                    })}
                    {anyExtra && <td className="px-3 py-2"><div className="flex flex-wrap gap-x-4 gap-y-1">{extras(r).map(([a, cell]) => <label key={a} className="inline-flex items-center gap-1.5 whitespace-nowrap text-[12px]">{control(cell, r.label)}{cell.label}</label>)}</div></td>}
                  </tr>
                ))}
              </tbody>
            </table></TableScroll>
          </div>
        </section>
      ))}
    </div>
  );
}
