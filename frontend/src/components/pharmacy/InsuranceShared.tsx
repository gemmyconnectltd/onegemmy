"use client";

import type { ReactNode } from "react";
import { Search } from "lucide-react";
import { Input, Select } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { apiErrorMessage } from "@/lib/api/errors";
import { fmtDate } from "@/lib/date";
import { formatMoney } from "@/lib/money";
import type { ApiInsurancePlan, ApiInsuranceProvider, InsuranceClaimStatus } from "@/lib/api";

export type ActiveFilter = "all" | "active" | "inactive";

export function activeParam(value: ActiveFilter): boolean | undefined {
  return value === "all" ? undefined : value === "active";
}

export function StatusBadge({ active, activeLabel = "Active", inactiveLabel = "Inactive" }: { active: boolean; activeLabel?: string; inactiveLabel?: string }) {
  return <span className={`pesaa-badge ${active ? "pesaa-badge-success" : "pesaa-badge-neutral"}`}>{active ? activeLabel : inactiveLabel}</span>;
}

/** A claim's steps, in the words the pharmacy uses. */
export const CLAIM_STATUS: Record<InsuranceClaimStatus, string> = {
  draft: "To send", submitted: "Waiting for answer", approved: "Accepted", partially_approved: "Accepted in part", rejected: "Refused", paid: "Paid", cancelled: "Cancelled",
};

export function ClaimStatusBadge({ status }: { status: InsuranceClaimStatus }) {
  const tone = status === "approved" || status === "paid" ? "success" : status === "rejected" ? "error" : status === "partially_approved" || status === "draft" ? "warning" : "neutral";
  return <span className={`pesaa-badge pesaa-badge-${tone}`}>{CLAIM_STATUS[status]}</span>;
}

export function InsuranceToolbar({ search, onSearch, active, onActiveChange, action, placeholder = "Search insurance records" }: {
  search: string; onSearch: (value: string) => void; active: ActiveFilter; onActiveChange: (value: ActiveFilter) => void; action?: ReactNode; placeholder?: string;
}) {
  return (
    <div className="pesaa-responsive-toolbar flex flex-wrap items-end gap-3">
      <div className="relative min-w-[220px] flex-1">
        <Search size={16} className="pointer-events-none absolute left-3 top-3 text-muted" aria-hidden />
        <Input aria-label={placeholder} className="pl-9" placeholder={placeholder} value={search} onChange={(event) => onSearch(event.target.value)} />
      </div>
      <Select aria-label="Record status" className="w-40" value={active} onChange={(event) => onActiveChange(event.target.value as ActiveFilter)}>
        <option value="all">All statuses</option>
        <option value="active">Active</option>
        <option value="inactive">Inactive</option>
      </Select>
      {action}
    </div>
  );
}

export function PageError({ error, fallback }: { error: unknown; fallback: string }) {
  return <p role="alert" className="rounded-xl border border-red-500/30 bg-red-500/5 px-4 py-3 text-sm text-red-700 dark:text-red-400">{apiErrorMessage(error, fallback)}</p>;
}

export function dateLabel(value: string | null | undefined): string {
  return value ? fmtDate(value) : "—";
}

export function percentLabel(value: number | string | null | undefined): string {
  return value == null ? "—" : `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })}%`;
}

export function moneyLabel(value: number | string | null | undefined, currency: string): string {
  return formatMoney(value, currency);
}

export function providerLabel(provider: ApiInsuranceProvider): string {
  return `${provider.name} (${provider.code})`;
}

export function planLabel(plan: ApiInsurancePlan): string {
  return `${plan.name} · ${plan.provider_name}`;
}

export function EmptyHint({ children }: { children: ReactNode }) {
  return <p className="text-xs text-muted">{children}</p>;
}

export function DrawerFooter({ onCancel, busy, submitLabel = "Save changes", formId }: { onCancel: () => void; busy: boolean; submitLabel?: string; formId?: string }) {
  return <div className="flex gap-2"><Button type="button" variant="secondary" className="flex-1" disabled={busy} onClick={onCancel}>Cancel</Button><Button type="submit" form={formId} className="flex-1" loading={busy} loadingLabel="Saving…">{submitLabel}</Button></div>;
}
