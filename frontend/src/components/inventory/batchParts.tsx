"use client";

import { AlertTriangle } from "lucide-react";
import type { ReactNode } from "react";
import { useWorkspaceBranches } from "@/lib/api/hooks";
import type { Lot } from "@/lib/api/lots";
import { useAppConfig } from "@/lib/appConfig";
import { useCanSeeCost } from "@/lib/costVisibility";
import { fmtMoney } from "@/lib/config";
import { BranchPicker } from "./BranchPicker";

const TONES = {
  good: "bg-emerald-100 text-emerald-700", warn: "bg-amber-100 text-amber-700", bad: "bg-red-100 text-red-700", plain: "bg-surface text-muted ring-1 ring-border",
};
export function Pill({ tone, children }: { tone: keyof typeof TONES; children: ReactNode }) {
  return <span className={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold ${TONES[tone]}`}>{children}</span>;
}

/** "12 days left", "Expires today", "Expired 10 days ago": always in words, the colour only repeats it. */
export function timeLeft(days: number | null): string {
  if (days === null) return "No date";
  if (days === 0) return "Expires today";
  const n = `${Math.abs(days).toLocaleString()} ${Math.abs(days) === 1 ? "day" : "days"}`;
  return days < 0 ? `Expired ${n} ago` : `${n} left`;
}
export function TimeLeft({ days }: { days: number | null }) {
  return <Pill tone={days === null ? "plain" : days <= 30 ? "bad" : days <= 90 ? "warn" : "good"}>{timeLeft(days)}</Pill>;
}

export const qty = (n: number, unit?: string | null) => `${n.toLocaleString(undefined, { maximumFractionDigits: 3 })}${unit ? ` ${unit}` : ""}`;

/** What is left of a batch: in stock, and what is in quarantine beside it. */
export function Remaining({ lot }: { lot: Lot }) {
  return (
    <span className="tabular-nums">
      {qty(lot.remaining, lot.unit)}
      {lot.on_hold > 0 && <span className="block text-[11px] font-normal text-(--warning)">{qty(lot.on_hold)} in quarantine</span>}
    </span>
  );
}

/** Money at cost in the business currency, or null for people who may not see costs. */
export function useCostMoney(): (n: number | null | undefined) => string | null {
  const see = useCanSeeCost();
  const { currencySymbol } = useAppConfig();
  return (n) => (see && n != null ? fmtMoney(n, currencySymbol) : null);
}

export const batches = (n: number) => `${n.toLocaleString()} ${n === 1 ? "batch" : "batches"}`;

/** The branch in view, the same choice as the top bar; hidden for people who work in one branch. */
export function BatchBranchPicker() {
  const branches = useWorkspaceBranches(1);
  return <BranchPicker branches={branches.data?.items ?? []} />;
}

export function Notice({ tone, children, action }: { tone: "warning" | "error"; children: ReactNode; action?: ReactNode }) {
  const look = tone === "error" ? "border-red-500/30 bg-red-500/5" : "border-amber-500/30 bg-amber-500/5";
  return (
    <div role={tone === "error" ? "alert" : "note"} className={`flex flex-wrap items-center gap-3 rounded-xl border px-4 py-3 text-sm ${look}`}>
      <AlertTriangle size={18} aria-hidden className={`shrink-0 ${tone === "error" ? "text-(--error)" : "text-(--warning)"}`} />
      <div className="min-w-0 flex-1 basis-56">{children}</div>
      {action}
    </div>
  );
}
