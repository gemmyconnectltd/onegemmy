"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import type { ReactNode } from "react";
import { useAppConfig } from "@/lib/appConfig";
import { formatMoney } from "@/lib/money";
import { Badge } from "@/components/cash/shared";
import { toast } from "@/lib/feedback";

export { Badge, Empty, FilterBar, Panel, PanelLink, PeriodField, dateTime, plural, shortDate, todayISO } from "@/components/cash/shared";

export const TAX_BASE = "/tax";

/** Amounts in the business currency with its code ("RWF 8,000"). */
export function useTaxMoney() {
  const { currency } = useAppConfig();
  return (value: string | number | null | undefined) => formatMoney(Number(value ?? 0), currency, { showCode: true });
}

export const rateLabel = (rate: string | number | null | undefined) => (rate === null || rate === undefined ? "—" : `${Number(rate).toLocaleString("en", { maximumFractionDigits: 4 })}%`);
export const words = (s: string | null | undefined) => (s ? s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()) : "—");

type Tone = "success" | "warning" | "error" | "neutral";
const STATUS: Record<string, [string, Tone]> = {
  draft: ["Draft", "neutral"], pending_review: ["Pending review", "warning"], approved: ["Approved", "success"], retired: ["Retired", "neutral"],
  open: ["Open", "neutral"], under_review: ["Under review", "warning"], filed: ["Filed", "success"], partially_paid: ["Partially paid", "warning"],
  paid: ["Paid", "success"], closed: ["Closed", "neutral"], pending: ["Waiting for approval", "warning"], posted: ["Posted", "success"],
  reversed: ["Reversed", "neutral"], rejected: ["Rejected", "error"], legacy: ["Old record (not posted)", "neutral"], resolved: ["Resolved", "success"],
  active: ["Active", "success"], suspended: ["Suspended", "warning"], deregistered: ["Deregistered", "neutral"],
};
export function StatusBadge({ status, overdue }: { status: string; overdue?: boolean }) {
  const [label, tone] = STATUS[status] ?? [words(status), "neutral" as Tone];
  return <span className="inline-flex flex-wrap items-center gap-1.5"><Badge tone={tone}>{label}</Badge>{overdue && <Badge tone="error">Overdue</Badge>}</span>;
}

/** The page header every Tax Management page uses: title and description left, actions top-right on every page (stacked on phones). */
export function TaxPageHeader({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return (
    <header className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
      <div className="min-w-0 md:max-w-3xl">
        <h1 className="pesaa-page-title text-foreground">{title}</h1>
        <p className="mt-0.5 text-sm text-muted">{description}</p>
      </div>
      {children && <div className="flex shrink-0 flex-wrap items-center gap-2 md:justify-end">{children}</div>}
    </header>
  );
}

/** Tax tables: headers line up with their cells (left, or right for amounts). */
export const TAX_TABLE = "[&_th]:text-left [&_th.text-right]:text-right";

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm font-medium text-red-700">{error}</div>;
}

export const errorText = (e: unknown, fallback = "That did not work. Try again.") =>
  apiErrorMessage(e, fallback);

/** Run a module action, show its outcome as a toast, and return whether it worked. */
export async function runAction<T>(fn: () => Promise<T>, success: string, onError?: (message: string) => void): Promise<T | null> {
  try {
    const result = await fn();
    toast(success, "success");
    return result;
  } catch (e) {
    const message = errorText(e);
    if (onError) onError(message); else toast(message, "error", 6000);
    return null;
  }
}

/** A newly generated idempotency key for a form (a retried submit never records twice). */
export const newClientReference = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID().replace(/-/g, "") : `${Date.now()}${Math.random().toString(16).slice(2)}`);
