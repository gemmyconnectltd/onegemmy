"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { TableScroll } from "@/components/ui/TableScroll";
import { cn } from "@/lib/utils";

/** An up-or-down change as a pill: green when it is good news, red when not (more expenses is not); arrow and % as text. */
export function ChangePill({ percent, inverse, label }: { percent: number | null | undefined; inverse?: boolean; label: string }) {
  if (percent === null || percent === undefined) return null;
  const up = percent >= 0, good = inverse ? !up : up;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={cn("pesaa-badge shrink-0 tabular-nums", good ? "pesaa-badge-success" : "pesaa-badge-error")} title={`Compared with ${label}`}>
      <Icon size={13} aria-hidden />{Math.abs(Math.round(percent))}%<span className="sr-only"> {up ? "higher" : "lower"} than {label}</span>
    </span>
  );
}

/** A stat tile: label, figure, change pill and a detail line, optionally a small trend line. Links to its report when given. */
export function Kpi({ label, value, note, href, percent, inverse, compareLabel, title, spark }: {
  label: string; value: string; note?: ReactNode; href?: string; percent?: number | null; inverse?: boolean; compareLabel?: string; title?: string; spark?: ReactNode;
}) {
  const body = (
    <div className="h-full min-w-0 rounded-xl border border-border bg-card p-4 transition-colors group-hover:border-accent">
      <div className="flex items-start justify-between gap-2">
        <p className="pesaa-label text-muted">{label}</p>
        {compareLabel && <ChangePill percent={percent} inverse={inverse} label={compareLabel} />}
      </div>
      <p className="mt-1 break-words text-xl font-semibold leading-tight tabular-nums text-foreground" title={title ?? value}>{value}</p>
      <div className="mt-2 flex items-end justify-between gap-3">
        {note ? <div className="min-w-0 text-xs text-muted">{note}</div> : <span />}
        {spark && <div className="h-8 w-24 shrink-0" aria-hidden>{spark}</div>}
      </div>
    </div>
  );
  return href ? <Link href={href} className="group block focus-visible:outline-2 focus-visible:outline-accent">{body}</Link> : <div className="group">{body}</div>;
}

export function Section({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) {
  return <section className="min-w-0 rounded-xl border border-border bg-card"><header className="flex items-center justify-between gap-2 border-b border-border px-4 py-3"><h2 className="pesaa-card-title text-foreground">{title}</h2>{action}</header><div className="p-4">{children}</div></section>;
}

/** A short ranked list with a bar per row. `color` defaults to the primary; `aside` is shown under the amount (e.g. "37%"). */
export function Bars({ rows, money, empty, color }: { rows: { key: string; label: string; value: number; sub?: string; aside?: string }[]; money: (n: number) => string; empty: string; color?: string }) {
  const max = Math.max(...rows.map((r) => r.value), 0);
  if (!rows.length) return <p className="py-4 text-center text-sm text-muted">{empty}</p>;
  return <ul className="space-y-3">{rows.map((r) => (
    <li key={r.key}><div className="mb-1 flex items-baseline justify-between gap-3 text-sm"><span className="min-w-0 truncate font-medium text-foreground">{r.label}</span><span className="shrink-0 font-semibold tabular-nums text-foreground">{money(r.value)}</span></div>
      <div className="h-1.5 overflow-hidden rounded-full bg-surface"><div className={cn("h-full rounded-full", !color && "bg-accent")} style={{ width: `${max ? Math.max(2, (r.value / max) * 100) : 0}%`, ...(color ? { backgroundColor: color } : {}) }} /></div>
      {(r.sub || r.aside) && <p className="mt-1 flex justify-between gap-2 text-xs text-muted"><span>{r.sub}</span><span className="tabular-nums">{r.aside}</span></p>}</li>
  ))}</ul>;
}


/** A small read-only table for report sections: first column is the name, the rest are right-aligned figures. */
export function MiniTable({ head, rows, empty, label }: { head: string[]; rows: (string | number)[][]; empty: string; label?: string }) {
  if (!rows.length) return <p className="py-6 text-center text-sm text-muted">{empty}</p>;
  return <TableScroll label={label} mobileLayout="cards"><table className="w-full min-w-[360px] text-left text-sm"><thead><tr className="border-b border-border text-xs text-muted">{head.map((h, i) => <th key={h} scope="col" className={`px-3 py-2 font-semibold ${i > 0 ? "text-right" : ""}`}>{h}</th>)}</tr></thead>
    <tbody className="divide-y divide-border">{rows.map((r, n) => <tr key={n}>{r.map((c, i) => <td key={i} className={`px-3 py-2 ${i === 0 ? "max-w-[240px] truncate font-medium text-foreground" : "text-right tabular-nums"}`}>{c}</td>)}</tr>)}</tbody></table></TableScroll>;
}

/** "Details" link at the top-right of an overview block; keeps the report filters. */
export function DetailsLink({ href, label = "Details" }: { href: string; label?: string }) {
  return <Link href={href} className="inline-flex min-h-11 shrink-0 items-center text-sm font-medium text-accent hover:underline focus-visible:outline-2 focus-visible:outline-accent md:min-h-0">{label} <span aria-hidden>&nbsp;→</span></Link>;
}

/** A label / value row used in overview blocks. */
export function Row({ label, value, href, tone }: { label: React.ReactNode; value: React.ReactNode; href?: string; tone?: "warning" | "error" }) {
  const v = <span className={cn("font-semibold tabular-nums", tone === "error" ? "text-(--error)" : tone === "warning" ? "text-(--warning)" : "text-foreground")}>{value}</span>;
  return <div className="flex items-center justify-between gap-3 py-1.5 text-sm"><span className="min-w-0 truncate text-muted">{label}</span>{href ? <Link href={href} className="hover:underline">{v}</Link> : v}</div>;
}
