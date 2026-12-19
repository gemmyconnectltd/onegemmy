"use client";

import { useEffect, useMemo, useState } from "react";
import { Search, Shield } from "lucide-react";

/** Quick login (development builds only): every business in the local database and its people, from the backend's local-only
 *  endpoint (GET /dev/login-accounts, which answers only on a local machine with a local database). Clicking a person fills the
 *  email and the local dev password (backend/scripts/dev_set_passwords.py gives every local account that password).
 *  Without that endpoint (another machine, a deployed build) the built-in demo accounts are shown as before. */

type Person = { email: string; name: string; role: string; platform_admin?: boolean };
type Group = { tenant: string; slug: string | null; users: Person[] };
export type PickedAccount = { email: string; password?: string };

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

/** The seeded demo accounts and their known passwords. */
const DEMO: Group[] = [
  { tenant: "Pesaa", slug: "onegemmy", users: [
    ["Admin", "admin@onegemmy.com"], ["Inventory manager", "inventory.manager@onegemmy.com"], ["Inventory staff", "inventory.staff@onegemmy.com"],
    ["Accounting manager", "accounting.manager@onegemmy.com"], ["Accounting staff", "accounting.staff@onegemmy.com"], ["HR manager", "hr.manager@onegemmy.com"],
    ["HR staff", "hr.staff@onegemmy.com"], ["Sales manager", "sales.manager@onegemmy.com"], ["Sales staff", "sales.staff@onegemmy.com"],
    ["Purchases manager", "procurement.manager@onegemmy.com"], ["Purchases staff", "procurement.staff@onegemmy.com"],
  ].map(([role, email]) => ({ email, name: role, role })) },
  { tenant: "FreshMart", slug: "freshmart", users: [
    ["Admin", "admin@freshmart.rw"], ["Inventory manager", "inventory.manager@freshmart.rw"], ["Accounting manager", "accounting.manager@freshmart.rw"],
    ["Sales manager", "sales.manager@freshmart.rw"], ["Purchases manager", "procurement.manager@freshmart.rw"], ["HR manager", "hr.manager@freshmart.rw"],
  ].map(([role, email]) => ({ email, name: role, role })) },
];
const KNOWN_PASSWORDS: Record<string, string> = Object.fromEntries(
  DEMO.flatMap((g) => g.users.map((u) => [u.email, u.email.startsWith("admin@") ? "admin123" : "user123"])));

export function LocalAccounts({ disabled, onPick }: { disabled?: boolean; onPick: (account: PickedAccount, slug: string | undefined) => void }) {
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [live, setLive] = useState(false);
  const [devPassword, setDevPassword] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  useEffect(() => {
    const ctrl = new AbortController();
    fetch(`${API_BASE}/dev/login-accounts`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((body: { data?: { groups?: Group[]; dev_password?: string } }) => {
        const found = body.data?.groups ?? [];
        setGroups(found.length ? found : DEMO);
        setLive(found.length > 0);
        setDevPassword(body.data?.dev_password ?? null);
      })
      .catch(() => { if (!ctrl.signal.aborted) setGroups(DEMO); });
    return () => ctrl.abort();
  }, []);

  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!groups) return [];
    if (!q) return groups;
    return groups.flatMap((g) => {
      if (g.tenant.toLowerCase().includes(q)) return [g];
      const users = g.users.filter((u) => `${u.name} ${u.email} ${u.role}`.toLowerCase().includes(q));
      return users.length ? [{ ...g, users }] : [];
    });
  }, [groups, search]);

  const people = groups?.reduce((n, g) => n + g.users.length, 0) ?? 0;
  const pick = (u: Person, g: Group) => onPick({ email: u.email, password: (live && devPassword) || KNOWN_PASSWORDS[u.email] }, g.slug ?? undefined);

  return (
    <div className="space-y-3">
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-[11px] text-muted/50 uppercase tracking-wider font-medium">{live ? "Local accounts" : "Demo accounts"}</p>
        {live && <p className="text-[11px] text-muted/60">{groups?.length.toLocaleString()} businesses · {people.toLocaleString()} people</p>}
      </div>
      {live && (
        <label className="relative block">
          <Search size={14} aria-hidden className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Find a business, person or email"
            aria-label="Find an account" className="h-10 w-full rounded-lg border border-border bg-card pl-9 pr-3 text-sm text-foreground outline-none focus:border-foreground/30" />
        </label>
      )}
      {groups === null ? <p className="text-xs text-muted">Loading accounts…</p> : (
        <div className={live ? "max-h-[26rem] space-y-3 overflow-y-auto pr-1" : "space-y-3"}>
          {!shown.length && <p className="text-xs text-muted">No account matches “{search}”.</p>}
          {shown.map((g) => (
            <div key={`${g.tenant}:${g.slug ?? ""}`}>
              <p className="text-[10px] text-muted/40 uppercase tracking-wider font-semibold mb-1.5">{g.tenant}</p>
              <div className="grid grid-cols-2 min-[380px]:grid-cols-3 gap-1.5">
                {g.users.map((u) => u.platform_admin ? (
                  <button key={u.email} type="button" disabled={disabled} onClick={() => pick(u, g)} title={u.email}
                    className="col-span-2 min-[380px]:col-span-3 border border-violet-500/30 bg-violet-500/5 p-3 rounded-lg hover:bg-violet-500/10 hover:border-violet-500/50 transition-all text-left cursor-pointer disabled:opacity-50 flex items-center gap-3">
                    <span className="w-8 h-8 rounded-lg bg-violet-500/20 flex items-center justify-center flex-shrink-0"><Shield size={14} className="text-violet-400" /></span>
                    <span className="min-w-0">
                      <span className="block truncate text-xs font-bold text-violet-400">{u.name}</span>
                      <span className="block truncate text-[10px] text-muted/60 mt-0.5">{u.email} → /admin</span>
                    </span>
                  </button>
                ) : (
                  <button key={u.email} type="button" disabled={disabled} onClick={() => pick(u, g)} title={u.email}
                    className="min-w-0 border border-border p-2.5 rounded-lg hover:border-foreground/20 hover:bg-surface/50 transition-all text-left cursor-pointer group disabled:opacity-50">
                    <span className="block truncate text-xs font-semibold text-foreground group-hover:text-accent transition-colors">{u.name}</span>
                    <span className="block truncate text-[10px] text-muted/60 mt-0.5">{u.role}</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
