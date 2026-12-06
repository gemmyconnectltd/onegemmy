"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";
import { useAppConfig } from "@/lib/appConfig";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";
import type { Can, CaseDisplay, CollectionStatus, DepositStatus } from "@/lib/api/cashControl";

export const CASH_BASE = "/accounting/undeposited";

/** Amounts in the business currency with its code ("RWF 8,000"). */
export function useCashMoney() {
  const { currency } = useAppConfig();
  return (value: string | number | null | undefined) => formatMoney(Number(value ?? 0), currency, { showCode: true });
}

export const shortDate = (value: string | null | undefined) =>
  value ? new Intl.DateTimeFormat("en", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(`${value.slice(0, 10)}T00:00:00Z`)) : "—";
export const dateTime = (value: string | null | undefined) =>
  value ? new Intl.DateTimeFormat("en", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(value)) : "—";
export const todayISO = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
export const addDays = (iso: string, days: number) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + days); return d.toISOString().slice(0, 10); };

type Tone = "success" | "warning" | "error" | "neutral";
const TONE: Record<Tone, string> = { success: "pesaa-badge-success", warning: "pesaa-badge-warning", error: "pesaa-badge-error", neutral: "pesaa-badge-neutral" };

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`pesaa-badge ${TONE[tone]}`}><span className="h-1 w-1 rounded-full bg-current" aria-hidden /><span className="whitespace-nowrap">{children}</span></span>;
}

const CASE: Record<CaseDisplay, [string, Tone]> = {
  draft: ["Draft", "neutral"], pending_review: ["Pending review", "warning"], approved: ["Approved", "success"], rejected: ["Rejected", "error"],
  clarification: ["Clarification required", "warning"], partially_deposited: ["Partially deposited", "warning"], overdue: ["Overdue", "error"],
  closed: ["Fully deposited", "success"], reversed: ["Reversed", "neutral"],
};
export const caseLabel = (s: CaseDisplay) => CASE[s]?.[0] ?? s;
export function CaseBadge({ status, escalated }: { status: CaseDisplay; escalated?: boolean }) {
  const [label, tone] = CASE[status] ?? [status, "neutral"];
  return <span className="inline-flex items-center gap-1.5"><Badge tone={tone}>{label}</Badge>{escalated && <Badge tone="error">Escalated</Badge>}</span>;
}

const DEPOSIT: Record<DepositStatus, [string, Tone]> = {
  pending: ["Waiting for finance", "warning"], confirmed: ["Confirmed", "success"], rejected: ["Rejected", "error"], reversed: ["Reversed", "neutral"],
};
export function DepositBadge({ status }: { status: DepositStatus }) { const [l, t] = DEPOSIT[status]; return <Badge tone={t}>{l}</Badge>; }

const COLLECTION: Record<CollectionStatus, [string, Tone]> = {
  held: ["Not deposited", "warning"], partly_banked: ["Partly deposited", "warning"], reserved: ["Deposit pending", "neutral"],
  banked: ["Deposited", "success"], reversed: ["Sale reversed", "neutral"],
};
export function CollectionBadge({ status }: { status: CollectionStatus }) { const [l, t] = COLLECTION[status]; return <Badge tone={t}>{l}</Badge>; }

export const TABS: { href: string; label: string; show?: (can: Can) => boolean }[] = [
  { href: CASH_BASE, label: "Overview" },
  { href: `${CASH_BASE}/collections`, label: "Cash collections" },
  { href: `${CASH_BASE}/deposits`, label: "Deposits" },
  { href: `${CASH_BASE}/approvals`, label: "Approvals" },
  { href: `${CASH_BASE}/reconciliation`, label: "Reconciliation", show: (c) => c.reconcile },
  { href: `${CASH_BASE}/reports`, label: "Reports", show: (c) => c.sees_all },
  { href: `${CASH_BASE}/settings`, label: "Retention policy", show: (c) => c.configure },
];

export function CashTabs({ can }: { can?: Can }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Undeposited funds" className="no-scrollbar flex overflow-x-auto border-b border-border">
      {TABS.filter((t) => !t.show || (can && t.show(can))).map((t) => {
        const on = t.href === CASH_BASE ? pathname === CASH_BASE : pathname.startsWith(t.href);
        return <Link key={t.href} href={t.href} aria-current={on ? "page" : undefined}
          className={cn("whitespace-nowrap border-b-2 px-3.5 py-3 text-[13px] font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-accent",
            on ? "border-accent text-accent" : "border-transparent text-muted hover:border-border hover:text-foreground")}>{t.label}</Link>;
      })}
    </nav>
  );
}

/** Deposit and retention-case details open over any page from ?deposit= / ?case=, so every record has a link. */
export function useRecordLinks() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const open = (kind: "deposit" | "case", id: string | null) => {
    const next = new URLSearchParams(params.toString());
    next.delete("deposit");
    next.delete("case");
    if (id) next.set(kind, id);
    const q = next.toString();
    router.push(q ? `${pathname}?${q}` : pathname, { scroll: false });
  };
  return { deposit: params.get("deposit"), case: params.get("case"), openDeposit: (id: string | null) => open("deposit", id), openCase: (id: string | null) => open("case", id) };
}

export function Panel({ title, action, children, className }: { title: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("min-w-0 rounded-xl border border-border bg-card", className)}>
      <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-3"><h2 className="pesaa-card-title">{title}</h2>{action}</header>
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-center text-sm text-muted">{children}</p>;
}

/** Money figures that must read clearly: amounts held in amber, overdue in red, nothing held in green. */
export function Amount({ value, tone }: { value: string; tone?: "held" | "overdue" | "clear" }) {
  const money = useCashMoney();
  const color = tone === "overdue" ? "text-(--error)" : tone === "held" && Number(value) > 0 ? "text-(--warning)" : tone === "clear" ? "text-(--success)" : "";
  return <span className={cn("tabular-nums font-semibold", color)}>{money(value)}</span>;
}
