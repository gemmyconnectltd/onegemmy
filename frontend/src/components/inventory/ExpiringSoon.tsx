"use client";

import Link from "next/link";
import { AlarmClock } from "lucide-react";
import { DetailsLink } from "@/components/reports/parts";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { useLotSummary, useLots } from "@/lib/api/lots";
import { useBatchExpiryOn } from "@/lib/batches";
import { useCan } from "@/lib/can";
import { TimeLeft, batches, qty, useCostMoney } from "./batchParts";

/** A pharmacy's expiry at a glance, on the business and inventory overviews: the two figures and the batches to deal with first. */
export function ExpiringSoon() {
  const can = useCan();
  const on = useBatchExpiryOn() && can("stock", "read");
  const money = useCostMoney();
  const figures = useLotSummary(on);
  const list = useLots(1, 5, { status: "near" }, on);
  if (!on) return null;
  if (figures.isLoading || list.isLoading) return <Skeleton className="h-48" label="Loading expiring medicine" />;
  if (figures.error || !figures.data) return <LoadError title="Could not load expiring medicine" error={figures.error} onRetry={() => { void figures.refetch(); void list.refetch(); }} />;
  const f = figures.data, rows = list.data?.items ?? [];
  const tiles: { label: string; n: number; hint: string; href: string; tone: string }[] = [
    { label: "Expiring within 90 days", n: f.near.batches, hint: [money(f.near.cost_value), `${f.within_30.batches} within 30 days`].filter(Boolean).join(" · "), href: "/inventory/expiry", tone: "text-(--warning)" },
    { label: "Expired, still in stock", n: f.expired.batches, hint: [money(f.expired.cost_value), "blocked at the till"].filter(Boolean).join(" · "), href: "/inventory/expiry?show=expired", tone: "text-(--error)" },
    { label: "In quarantine", n: f.quarantined.batches, hint: [money(f.quarantined.cost_value), "not sellable"].filter(Boolean).join(" · "), href: "/inventory/batches?status=quarantined", tone: "text-foreground" },
  ];
  return (
    <section aria-label="Medicine expiry" className="min-w-0 rounded-xl border border-border bg-card">
      <header className="flex items-center justify-between gap-3 px-4 pt-4 md:px-5">
        <h2 className="flex min-w-0 items-center gap-2 pesaa-card-title text-foreground"><span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-accent"><AlarmClock size={17} aria-hidden /></span><span className="truncate">Medicine expiry</span></h2>
        <DetailsLink href="/inventory/expiry" label="View all" />
      </header>
      <div className="grid gap-4 px-4 pb-4 pt-3 md:px-5 lg:grid-cols-2">
        <ul className="grid content-start gap-2 sm:grid-cols-3 lg:grid-cols-1">{tiles.map((t) => (
          <li key={t.label}><Link href={t.href} className="block h-full rounded-lg border border-border p-3 hover:border-accent/40 focus-visible:outline-2 focus-visible:outline-accent">
            <p className="text-xs font-medium text-muted">{t.label}</p>
            <p className={`mt-1 text-lg font-extrabold tracking-tight sm:text-xl ${t.n ? t.tone : "text-foreground"}`}>{batches(t.n)}</p>
            <p className="text-[11px] text-muted">{t.hint}</p></Link></li>))}</ul>
        {rows.length === 0 ? <p className="flex min-h-20 items-center justify-center text-center text-sm text-muted">No medicine expires in the next 90 days.</p> : (
          <ul className="divide-y divide-border">{rows.map((r) => (
            <li key={r.id}><Link href={`/inventory/expiry?batch=${r.id}`} className="flex min-h-11 items-center justify-between gap-3 py-2 hover:bg-surface/50 focus-visible:outline-2 focus-visible:outline-accent">
              <span className="min-w-0"><span className="block truncate text-sm font-medium">{r.product_name}</span><span className="block truncate text-xs text-muted"><span className="font-mono">{r.batch_number}</span> · {qty(r.remaining, r.unit)}{r.branch_name && ` · ${r.branch_name}`}</span></span>
              <TimeLeft days={r.days_left} /></Link></li>))}</ul>
        )}
      </div>
    </section>
  );
}
