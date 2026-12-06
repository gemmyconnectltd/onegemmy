"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { ChevronRight, Download, Printer, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useAppConfig } from "@/lib/appConfig";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";
import { toCsv, type CsvColumn } from "@/lib/cashPlan";
import type { CaseBrief, CaseEvent, CollectionStatus, DepositProgress, DepositStatus, ReviewStatus } from "@/lib/api/cashControl";
import type { PeriodValue } from "@/lib/period";

export const CASH_BASE = "/cash-management";

// ── Formatting ───────────────────────────────────────────────────────────────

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
export const plural = (n: number, word: string, many = `${word}s`) => `${n} ${n === 1 ? word : many}`;
/** A case's or batch's age: "Today", "1 day", "3 days" (never "Today old"). */
export const daysLabel = (n: number) => (n <= 0 ? "Today" : n === 1 ? "1 day" : `${n} days`);
/** When something happened, relative to today: "today", "1 day ago", "3 days ago". */
export const agoLabel = (n: number) => (n <= 0 ? "today" : n === 1 ? "1 day ago" : `${n} days ago`);

// ── Status ───────────────────────────────────────────────────────────────────

type Tone = "success" | "warning" | "error" | "neutral";
const TONE: Record<Tone, string> = { success: "pesaa-badge-success", warning: "pesaa-badge-warning", error: "pesaa-badge-error", neutral: "pesaa-badge-neutral" };

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`pesaa-badge ${TONE[tone]}`}><span className="h-1 w-1 rounded-full bg-current" aria-hidden /><span className="whitespace-nowrap">{children}</span></span>;
}

const REVIEW: Record<ReviewStatus, [string, Tone]> = {
  draft: ["Draft", "neutral"], pending_review: ["Pending review", "warning"], approved: ["Approved", "success"], rejected: ["Rejected", "error"],
  clarification: ["Clarification required", "warning"],
};
const PROGRESS: Record<DepositProgress, [string, Tone]> = { held: ["Held", "warning"], partial: ["Partially deposited", "warning"], deposited: ["Fully deposited", "success"] };
export const reviewLabel = (s: ReviewStatus) => REVIEW[s]?.[0] ?? s;
export const progressLabel = (s: DepositProgress) => PROGRESS[s]?.[0] ?? s;
export function ReviewBadge({ status }: { status: ReviewStatus }) { const [l, t] = REVIEW[status] ?? [status, "neutral"]; return <Badge tone={t}>{l}</Badge>; }
export function ProgressBadge({ status }: { status: DepositProgress }) { const [l, t] = PROGRESS[status] ?? [status, "neutral"]; return <Badge tone={t}>{l}</Badge>; }

/** A case's state at a glance: its review and its deposit progress side by side, with Overdue and Escalated when they apply. */
export function CaseBadge({ c }: { c: Pick<CaseBrief, "status" | "review_status" | "deposit_progress" | "overdue" | "escalated"> }) {
  if (c.status === "reversed") return <Badge tone="neutral">Reversed</Badge>;
  if (c.status === "closed") return <Badge tone="success">Closed · fully deposited</Badge>;
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <ReviewBadge status={c.review_status} /><ProgressBadge status={c.deposit_progress} />
      {c.overdue && <Badge tone="error">Overdue</Badge>}{c.escalated && <Badge tone="error">Escalated</Badge>}
    </span>
  );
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

/** Money that must read clearly: held cash in amber, overdue in red, settled in green. */
export function Amount({ value, tone, className }: { value: string | number; tone?: "held" | "overdue" | "clear"; className?: string }) {
  const money = useCashMoney();
  const n = Number(value);
  const color = tone === "overdue" && n > 0 ? "text-(--error)" : tone === "held" && n > 0 ? "text-(--warning)" : tone === "clear" ? "text-(--success)" : "";
  return <span className={cn("whitespace-nowrap tabular-nums font-semibold", color, className)}>{money(value)}</span>;
}

// ── Navigation ───────────────────────────────────────────────────────────────

/** Records open over any page of the section from ?collection= / ?deposit= / ?case=, so every record has a link and Back closes it. */
export function useRecordLinks() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const open = (kind: "collection" | "deposit" | "case" | "till", id: string | null) => {
    const next = new URLSearchParams(params.toString());
    ["collection", "deposit", "case", "till"].forEach((k) => next.delete(k));
    if (id) next.set(kind, id);
    const q = next.toString();
    router.push(q ? `${pathname}?${q}` : pathname, { scroll: false });
  };
  return {
    collection: params.get("collection"), deposit: params.get("deposit"), case: params.get("case"), till: params.get("till"),
    openCollection: (id: string | null) => open("collection", id), openDeposit: (id: string | null) => open("deposit", id), openCase: (id: string | null) => open("case", id),
    openTill: (id: string | null) => open("till", id),
  };
}

// ── Layout pieces ────────────────────────────────────────────────────────────

/** A titled card, the same as Inventory's overview cards: an icon tile and title, an optional line under it, an action on the right. */
export function Panel({ title, description, action, children, className, flush, icon: Icon }: {
  title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string; flush?: boolean; icon?: LucideIcon;
}) {
  return (
    <section aria-label={title} className={cn("flex min-w-0 flex-col rounded-xl border border-border bg-card", className)}>
      <header className="flex flex-wrap items-start justify-between gap-3 px-4 pt-4 pb-3 md:px-5">
        <div className="flex min-w-0 items-start gap-2">
          {Icon && <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-accent"><Icon size={17} aria-hidden /></span>}
          <div className="min-w-0"><h2 className="pesaa-card-title text-foreground">{title}</h2>{description && <p className="mt-0.5 text-xs text-muted">{description}</p>}</div>
        </div>
        {action}
      </header>
      <div className={cn("flex-1", flush ? "" : "px-4 pb-4 md:px-5")}>{children}</div>
    </section>
  );
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <div className="flex flex-col items-center gap-2 py-8 text-center"><p className="text-sm text-muted">{children}</p>{action}</div>;
}

export function PanelLink({ href, children }: { href: string; children: ReactNode }) {
  return <Link href={href} className="inline-flex items-center gap-0.5 text-xs font-semibold text-accent hover:underline">{children}<ChevronRight size={14} aria-hidden /></Link>;
}

/** Filters sit in one wrapping row; "Clear" appears only when something is filtered. */
export function FilterBar({ children, onClear, active, end }: { children: ReactNode; onClear?: () => void; active?: boolean; end?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end gap-3">
      {children}
      {active && onClear && <Button variant="ghost" size="sm" className="mb-1" onClick={onClear}>Clear filters</Button>}
      {end && <div className="ml-auto flex items-end gap-2">{end}</div>}
    </div>
  );
}

/** The shared period picker with its label above it, so it lines up with the other labelled filters in a FilterBar. */
export function PeriodField({ label, value, onChange, clearable = true, align = "start", className }: {
  label: string; value: PeriodValue; onChange: (v: PeriodValue) => void; clearable?: boolean; align?: "start" | "end"; className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <span className="mb-1 block text-[13px] font-medium text-foreground" aria-hidden>{label}</span>
      <PeriodFilter label={label} value={value} onChange={onChange} clearable={clearable} align={align} showLabel={false} className="w-full sm:w-auto" />
    </div>
  );
}

/** Status chips with counts (a filter, not navigation). */
export function Segments<T extends string>({ value, onChange, items, label }: {
  value: T; onChange: (v: T) => void; items: { value: T; label: string; count?: number; tone?: Tone }[]; label: string;
}) {
  return (
    <div role="tablist" aria-label={label} className="no-scrollbar flex gap-1.5 overflow-x-auto pb-0.5">
      {items.map((i) => {
        const on = i.value === value;
        return (
          <button key={i.value} role="tab" aria-selected={on} type="button" onClick={() => onChange(i.value)}
            className={cn("inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-accent",
              on ? "border-accent bg-accent/10 text-accent" : "border-border bg-card text-muted hover:text-foreground")}>
            {i.label}
            {i.count !== undefined && <span className={cn("tabular-nums", i.count > 0 && i.tone === "error" ? "text-(--error)" : i.count > 0 && i.tone === "warning" ? "text-(--warning)" : "")}>{i.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

/** Collected cash split into deposited and still held, with the share deposited. */
export function DepositedBar({ collected, deposited, held, compact }: { collected: number; deposited: number; held: number; compact?: boolean }) {
  const share = collected > 0 ? Math.min(100, Math.max(0, (deposited / collected) * 100)) : 0;
  return (
    <div className="min-w-0">
      <div className={cn("flex overflow-hidden rounded-full bg-(--warning)/20", compact ? "h-1.5" : "h-2.5")} role="img"
        aria-label={collected > 0 ? `${share.toFixed(0)}% deposited` : "No cash collected"}>
        <div className="bg-(--success)" style={{ width: `${share}%` }} />
      </div>
      {!compact && collected > 0 && <p className="mt-1.5 text-xs text-muted"><span className="font-semibold text-foreground">{share.toFixed(share >= 99.5 || share < 1 ? 0 : 1)}%</span> deposited{held > 0 ? " · the rest is still held" : ""}</p>}
    </div>
  );
}

// ── Records ──────────────────────────────────────────────────────────────────

/** A record as a tappable row on phones (tables keep their columns from the sm breakpoint up). */
export function RecordCard({ title, subtitle, amount, status, onClick, meta }: {
  title: ReactNode; subtitle?: ReactNode; amount?: ReactNode; status?: ReactNode; onClick?: () => void; meta?: ReactNode;
}) {
  const body = (
    <>
      <span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold">{title}</span>{subtitle && <span className="block truncate text-xs text-muted">{subtitle}</span>}{meta && <span className="mt-1 block">{meta}</span>}</span>
      <span className="flex shrink-0 flex-col items-end gap-1">{amount}{status}</span>
    </>
  );
  return onClick
    ? <button type="button" onClick={onClick} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-surface focus-visible:outline-2 focus-visible:outline-accent">{body}</button>
    : <div className="flex items-center gap-3 px-4 py-3">{body}</div>;
}

export function CardList({ children }: { children: ReactNode }) {
  return <div className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card sm:hidden">{children}</div>;
}

const EVENT: Record<string, string> = {
  opened: "Cash held: case opened", submitted: "Submitted for review", approved: "Approved", rejected: "Rejected", clarification: "Clarification requested",
  response: "Cashier answered", note: "Note added", expected_date: "Expected date changed", deposit: "Deposit recorded", deposit_reversed: "Deposit reversed",
  deposit_rejected: "Deposit rejected", closed: "Fully deposited: closed", reopened: "Reopened", evidence: "Evidence attached", escalated: "Escalated",
};
const EVENT_TONE: Record<string, string> = {
  approved: "bg-(--success)", closed: "bg-(--success)", deposit: "bg-(--success)", rejected: "bg-(--error)", deposit_reversed: "bg-(--error)",
  deposit_rejected: "bg-(--error)", clarification: "bg-(--warning)", reopened: "bg-(--warning)", escalated: "bg-(--error)",
};

/** A case's history, oldest first: who did what, when, and what changed. */
export function Timeline({ events }: { events: CaseEvent[] }) {
  const money = useCashMoney();
  return (
    <ol className="relative space-y-4 pl-5 before:absolute before:top-1.5 before:bottom-1.5 before:left-[5px] before:w-px before:bg-border">
      {events.map((e) => {
        const d = e.data ?? {};
        const extra = e.kind === "expected_date" ? `${shortDate(String(d.before))} → ${shortDate(String(d.after))}`
          : e.kind.startsWith("deposit") ? `${d.deposit ?? ""} · ${money(String(d.amount ?? 0))}`
          : e.kind === "opened" ? `${money(String(d.retained ?? 0))} held · expected ${shortDate(String(d.expected_date))}` : null;
        return (
          <li key={e.id} className="relative">
            <span className={cn("absolute top-1.5 -left-5 h-2.5 w-2.5 rounded-full ring-4 ring-card", EVENT_TONE[e.kind] ?? "bg-muted")} aria-hidden />
            <p className="text-sm font-semibold">{EVENT[e.kind] ?? e.kind}</p>
            <p className="text-xs text-muted">{e.actor ?? "Automatic"} · {dateTime(e.at)}{extra ? ` · ${extra}` : ""}</p>
            {e.comment && <p className="mt-1 whitespace-pre-line rounded-lg bg-surface px-3 py-2 text-sm">{e.comment}</p>}
          </li>
        );
      })}
    </ol>
  );
}

/** A searchable picker over a short local list (cashiers, managers). */
export function PersonPicker({ label, value, onChange, people, placeholder = "Search by name", allLabel, required }: {
  label: string; value: string; onChange: (id: string) => void; people: { id: string; name: string; hint?: string }[]; placeholder?: string; allLabel?: string; required?: boolean;
}) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const items = [...(allLabel ? [{ id: "", label: allLabel }] : []), ...people.filter((p) => !q || p.name.toLowerCase().includes(q)).map((p) => ({ id: p.id, label: p.name, hint: p.hint }))];
  const selected = people.find((p) => p.id === value)?.name ?? (allLabel && !value ? allLabel : undefined);
  return <SearchSelect label={label} value={value} selectedLabel={selected} query={query} onQueryChange={setQuery} items={items} onSelect={(id) => { onChange(id); setQuery(""); }} placeholder={placeholder} required={required} />;
}

// ── Export and print ─────────────────────────────────────────────────────────

export interface Column<T> extends CsvColumn<T> { numeric?: boolean }

function save(text: string, filename: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const escape = (s: unknown) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));

/** Export (CSV) and print the rows a report shows: exactly what is on screen, never recomputed. */
export function ReportActions<T>({ title, subtitle, rows, columns, filename, totals }: {
  title: string; subtitle: string; rows: T[]; columns: Column<T>[]; filename: string; totals?: { label: string; value: string }[];
}) {
  const print = () => {
    const w = window.open("", "_blank", "noopener=no,width=1000,height=800");
    if (!w) return;
    const head = columns.map((c) => `<th style="text-align:${c.numeric ? "right" : "left"}">${escape(c.label)}</th>`).join("");
    const body = rows.map((r) => `<tr>${columns.map((c) => `<td style="text-align:${c.numeric ? "right" : "left"}">${escape(c.value(r))}</td>`).join("")}</tr>`).join("");
    const sums = totals?.length ? `<p class="t">${totals.map((t) => `${escape(t.label)}: <b>${escape(t.value)}</b>`).join(" · ")}</p>` : "";
    w.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>${escape(title)}</title><style>
      body{margin:24px;color:#0F172A}h1{font-size:18px;margin:0}p{font-size:12px;color:#64748B;margin:4px 0 12px}.t{color:#0F172A}
      table{width:100%;border-collapse:collapse;font-size:11px}th{border-bottom:2px solid #0F172A;padding:6px 4px}td{border-bottom:1px solid #E2E8F0;padding:5px 4px}
    </style></head><body><h1>${escape(title)}</h1><p>${escape(subtitle)} · printed ${escape(new Date().toLocaleString())}</p>${sums}<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></body></html>`);
    w.document.close();
    w.focus();
    w.print();
  };
  return (
    <div className="flex gap-2">
      <Button variant="secondary" size="sm" disabled={!rows.length} onClick={() => save(toCsv(rows, columns), filename)}><Download aria-hidden />Export</Button>
      <Button variant="secondary" size="sm" disabled={!rows.length} onClick={print}><Printer aria-hidden />Print</Button>
    </div>
  );
}
