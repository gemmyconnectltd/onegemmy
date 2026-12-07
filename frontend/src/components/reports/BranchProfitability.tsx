"use client";

import Link from "next/link";
import { ChevronRight, Receipt, TrendingDown, TrendingUp, Wallet } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";
import { Skeleton } from "@/components/ui/LoadState";
import type { BranchDashboard } from "@/lib/api/reports";

type Profit = Extract<BranchDashboard["profit"], { status: "ok" }>;
const n = (v: string | number | null | undefined) => Number(v ?? 0);

const REASON: Record<string, string> = {
  no_access: "Profit and loss isn't available for your account.",
  off: "Accounting is turned off for this business, so there are no posted figures to show.",
  error: "Profit and loss couldn't be loaded. Refresh to try again.",
};

/** A branch's revenue, costs and profit or loss for a period, from its posted journals (the Income Statement for that branch).
 *  `pnlHref` links to the full Profit & Loss; leave it out when that report would open on a different branch. */
export function BranchProfitability({ section, loading, money, pnlHref, note }: {
  section: BranchDashboard["profit"] | undefined; loading?: boolean; money: (v: string | number) => string; pnlHref?: string; note?: string;
}) {
  if (loading) return <Skeleton className="h-48" label="Loading profitability" />;
  if (!section || section.status !== "ok") return <p className="rounded-xl border border-border bg-card px-4 py-6 text-center text-[13px] text-muted">{REASON[section?.status ?? "error"] ?? REASON.error}</p>;
  const p: Profit = section;
  // Cost of goods (and so gross profit) is left out for people who may not see cost prices: shown as "—", never as 0.
  const costHidden = p.cogs == null;
  const costs = n(p.cogs) + n(p.operating_expenses) + n(p.other_expenses);
  const net = n(p.net_profit);
  const prev = n(p.previous_net_profit);
  const lines: [string, number | null, "sub" | "total" | undefined][] = [
    ["Revenue", n(p.revenue), undefined],
    ["Cost of goods sold", costHidden ? null : -n(p.cogs), undefined],
    ["Gross profit", p.gross_profit == null ? null : n(p.gross_profit), "sub"],
    ["Operating expenses", -n(p.operating_expenses), undefined],
    ["Other income", n(p.other_income), undefined],
    ["Other expenses", -n(p.other_expenses), undefined],
  ];
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Revenue" icon={Wallet} value={money(p.revenue)} hint="Net of VAT" />
        <StatCard label="Total costs" icon={Receipt} color="#d97706" value={costHidden ? "—" : money(costs)} hint={costHidden ? "Needs See cost prices" : "Goods sold + expenses"} />
        <StatCard label={net < 0 ? "Net loss" : "Net profit"} icon={net < 0 ? TrendingDown : TrendingUp} tone={net < 0 ? "danger" : "default"} value={money(p.net_profit)}
          hint={`Previous period ${money(prev)}`} />
        <StatCard label="Gross profit" icon={TrendingUp} color="#0f766e" value={p.gross_profit == null ? "—" : money(p.gross_profit)} hint="Revenue − cost of goods sold" />
      </div>
      <div className="rounded-xl border border-border bg-card">
        <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
          <h3 className="text-[13px] font-bold text-foreground">Profit &amp; loss</h3>
          {pnlHref && <Link href={pnlHref} className="flex items-center gap-0.5 text-[11px] font-bold text-accent hover:underline">Full Profit &amp; Loss<ChevronRight size={11} /></Link>}
        </div>
        <dl className="space-y-1.5 p-4 text-[13px]">
          {lines.map(([label, v, kind]) => (
            <div key={label} className={`flex justify-between gap-2 ${kind === "sub" ? "border-t border-border pt-1.5 font-semibold" : ""}`}><dt className={kind ? "" : "text-muted"}>{label}</dt><dd className="tabular-nums">{v == null ? "—" : money(v)}</dd></div>
          ))}
          <div className={`flex justify-between gap-2 border-t border-border pt-1.5 font-bold ${net < 0 ? "text-red-600 dark:text-red-400" : "text-foreground"}`}><dt>{net < 0 ? "Net loss" : "Net profit"}</dt><dd className="tabular-nums">{money(net)}</dd></div>
          <p className="pt-1 text-[11px] text-muted">{note ?? "From this branch's posted journals. Entries not assigned to any branch aren't included."}</p>
        </dl>
      </div>
    </div>
  );
}
