"use client";
import type { ReactNode } from "react";
import { Search } from "lucide-react";
import { Field, Input, Select } from "@/components/ui/Form";
import { formatBase } from "@/lib/money";
import { useInsurers, type ClaimStatus } from "@/lib/api/insurance";

export const money = (value: number | null | undefined) => formatBase(value ?? 0);
export const percent = (value: number) => `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })}%`;
/** "3 Jan 2027 – 1 Feb 2027", one side open, or no limit. */
export const validity = (from: string | null, until: string | null) => (!from && !until ? "No date limit" : !until ? `From ${day(from)}` : !from ? `Until ${day(until)}` : `${day(from)} – ${day(until)}`);
export const day = (value: string | null | undefined) =>
  value ? new Intl.DateTimeFormat("en", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(`${value.slice(0, 10)}T00:00:00Z`)) : "—";

type Tone = "success" | "warning" | "error" | "neutral";
const TONE: Record<Tone, string> = { success: "pesaa-badge-success", warning: "pesaa-badge-warning", error: "pesaa-badge-error", neutral: "pesaa-badge-neutral" };

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`pesaa-badge ${TONE[tone]}`}><span className="h-1 w-1 rounded-full bg-current" aria-hidden /><span className="whitespace-nowrap">{children}</span></span>;
}

const STATUS: Record<ClaimStatus, [string, Tone]> = {
  Pending: ["To send", "warning"], Submitted: ["Sent", "neutral"], Approved: ["Approved", "neutral"], PartlyPaid: ["Partly paid", "warning"],
  Paid: ["Paid", "success"], Rejected: ["Rejected", "error"], Cancelled: ["Cancelled", "neutral"],
};
export const statusLabel = (s: ClaimStatus) => STATUS[s]?.[0] ?? s;
export function ClaimBadge({ status, overdue }: { status: ClaimStatus; overdue?: boolean }) {
  const [label, tone] = STATUS[status] ?? [status, "neutral" as Tone];
  return <span className="inline-flex flex-wrap gap-1"><Badge tone={tone}>{label}</Badge>{overdue && <Badge tone="error">Overdue</Badge>}</span>;
}

export function InsuranceHeader({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-start justify-between gap-3 pesaa-responsive-toolbar">
      <div className="min-w-0">
        <h1 className="pesaa-page-title text-foreground">{title}</h1>
        <p className="mt-0.5 text-sm text-muted">{description}</p>
      </div>
      {children && <div className="flex flex-wrap gap-2">{children}</div>}
    </header>
  );
}

export const INSURANCE_TYPES = [["public", "Public / government"], ["private", "Private"], ["employer", "Employer-sponsored"], ["community", "Community"], ["other", "Other"]] as const;
export const RELATIONSHIPS = [["self", "The member"], ["spouse", "Spouse"], ["child", "Child"], ["parent", "Parent"], ["other", "Other dependant"]] as const;

export type ActiveFilter = "all" | "active" | "off";
export const activeParam = (value: ActiveFilter) => (value === "all" ? undefined : value === "active");

/** Search, insurer and on/off: the filters of the Plans and Coverage rules lists. */
export function SetupFilter({ q, onQ, placeholder, provider, onProvider, active, onActive }: {
  q: string; onQ: (v: string) => void; placeholder: string; provider: string; onProvider: (v: string) => void; active: ActiveFilter; onActive: (v: ActiveFilter) => void;
}) {
  const insurers = useInsurers();
  return (
    <div className="mb-4 grid gap-3 sm:grid-cols-[minmax(0,20rem)_minmax(0,14rem)_minmax(0,10rem)]">
      <Field label="Search">
        <div className="relative"><Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
          <Input className="pl-8" value={q} onChange={(e) => onQ(e.target.value)} placeholder={placeholder} maxLength={100} /></div>
      </Field>
      <Field label="Insurer">
        <Select value={provider} onChange={(e) => onProvider(e.target.value)}>
          <option value="">All insurers</option>
          {(insurers.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
      </Field>
      <Field label="Status">
        <Select value={active} onChange={(e) => onActive(e.target.value as ActiveFilter)}><option value="all">All</option><option value="active">Active</option><option value="off">Switched off</option></Select>
      </Field>
    </div>
  );
}
