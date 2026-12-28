"use client";
import type { ReactNode } from "react";
import { formatBase } from "@/lib/money";
import type { ClaimStatus } from "@/lib/api/insurance";

export const money = (value: number | null | undefined) => formatBase(value ?? 0);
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

export const RELATIONSHIPS = [["self", "The member"], ["spouse", "Spouse"], ["child", "Child"], ["parent", "Parent"], ["other", "Other dependant"]] as const;
