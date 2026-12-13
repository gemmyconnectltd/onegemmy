"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { CalendarRange, Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { TableWrap } from "@/components/ui/Table";
import { Empty, ErrorNote, FilterBar, Panel, StatusBadge, TaxPageHeader, errorText, runAction, shortDate, useTaxMoney, TAX_TABLE } from "@/components/tax/shared";
import { TAX_TYPES, taxApi, useTaxAction, useTaxPeriods, type TaxType } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";
import { askConfirm, toast } from "@/lib/feedback";
import { cn } from "@/lib/utils";

export default function TaxPeriodsPage() {
  return <Suspense fallback={null}><Periods /></Suspense>;
}

function Periods() {
  const money = useTaxMoney();
  const router = useRouter();
  const params = useSearchParams();
  const { hasPermission } = useAuth();
  const [taxType, setTaxType] = useState("");
  const [status, setStatus] = useState(params.get("status") ?? "");
  const [year, setYear] = useState("");
  const [adding, setAdding] = useState(false);
  const [addingCommon, setAddingCommon] = useState(false);
  const q = useTaxPeriods({ tax_type: taxType || undefined, status: status || undefined, year: year ? Number(year) : undefined });
  const prepare = useTaxAction(taxApi.prepareReturn);
  const close = useTaxAction(taxApi.closePeriod);
  if (q.isError) return <LoadError title="Could not load tax periods" error={q.error} onRetry={() => q.refetch()} />;
  const thisYear = new Date().getFullYear();
  return (
    <>
      <TaxPageHeader title="Tax Periods" description="Each obligation: a tax over a period with its deadlines. Amounts come from the ledger and payments; a period closes once its return is filed, it is paid and reconciled.">
        {hasPermission("tax_returns:create") && <>
          <Button variant="secondary" onClick={() => setAdding(true)}><Plus aria-hidden />Add period</Button>
          <Button onClick={() => setAddingCommon(true)}><CalendarRange aria-hidden />Add common periods</Button>
        </>}
      </TaxPageHeader>
      <FilterBar active={!!(taxType || status || year)} onClear={() => { setTaxType(""); setStatus(""); setYear(""); }}>
        <Field label="Tax"><Select value={taxType} onChange={(e) => setTaxType(e.target.value)}><option value="">All</option>{TAX_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
        <Field label="Status"><Select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option><option value="overdue">Overdue</option>
          {["open", "under_review", "filed", "partially_paid", "paid", "closed"].map((s) => <option key={s} value={s}>{s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase())}</option>)}</Select></Field>
        <Field label="Year"><Select value={year} onChange={(e) => setYear(e.target.value)}><option value="">All</option>{[0, 1, 2, 3].map((i) => <option key={i} value={thisYear - i}>{thisYear - i}</option>)}</Select></Field>
      </FilterBar>
      {!q.data ? <Skeleton className="h-64" /> : !q.data.length ? (taxType || status || year
        ? <Panel title="No periods match"><Empty>Nothing matches these filters. <button type="button" className="font-semibold text-accent hover:underline" onClick={() => { setTaxType(""); setStatus(""); setYear(""); }}>Clear filters</button></Empty></Panel>
        : <Panel title="No periods yet"><Empty action={hasPermission("tax_returns:create") ? <span className="flex justify-center"><Button size="sm" onClick={() => setAddingCommon(true)}><CalendarRange aria-hidden />Add common periods</Button></span> : undefined}>Periods come from your registrations&apos; filing calendar in the <Link href="/tax/profile" className="font-semibold text-accent hover:underline">Tax Profile</Link>, or create a whole year at once.</Empty></Panel>) : (
        <TableWrap className={TAX_TABLE}>
          <table>
            <thead><tr><th>Tax</th><th>Period</th><th>Return due</th><th>Payment due</th><th className="text-right">Charged</th><th className="text-right">Claimable</th><th className="text-right">Due</th><th className="text-right">Paid</th><th className="text-right">Outstanding</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{q.data.map((p) => (
              <tr key={p.id}><td className="font-medium">{p.tax_type_label}</td><td className="whitespace-nowrap">{p.label}<span className="block text-xs text-muted">{shortDate(p.start_date)} – {shortDate(p.end_date)}</span></td>
                <td className={cn("whitespace-nowrap", p.filing_overdue && "font-medium text-(--error)")}>{shortDate(p.filing_due)}</td>
                <td className={cn("whitespace-nowrap", p.overdue && "font-medium text-(--error)")}>{shortDate(p.payment_due)}</td>
                <td className="text-right tabular-nums">{money(p.output)}</td><td className="text-right tabular-nums">{money(p.input)}</td>
                <td className="text-right tabular-nums">{money(p.amount_due)}</td><td className="text-right tabular-nums">{money(p.paid)}</td>
                <td className="text-right font-semibold tabular-nums">{money(p.outstanding)}</td>
                <td><StatusBadge status={p.status} overdue={p.overdue || p.filing_overdue} />{p.return && <span className="block font-mono text-xs text-muted">{p.return.reference}</span>}</td>
                <td className="whitespace-nowrap text-right">
                  {p.return ? <Button size="sm" variant="ghost" onClick={() => router.push(`/tax/returns?open=${p.return!.id}`)}>Return</Button>
                    : p.status !== "closed" && hasPermission("tax_returns:create") && <Button size="sm" variant="secondary" loading={prepare.isPending && prepare.variables === p.id}
                      onClick={() => void runAction(() => prepare.mutateAsync(p.id), "Return prepared from the ledger").then((r) => r && router.push(`/tax/returns?open=${r.id}`))}>Prepare return</Button>}
                  {p.status !== "closed" && hasPermission("tax_returns:approve") && ["paid", "filed"].includes(p.status) && Number(p.outstanding) <= 0 &&
                    <Button size="sm" variant="ghost" onClick={async () => { if (await askConfirm({ title: `Close ${p.tax_type_label} ${p.label}?`, message: "A closed period is final: its figures are kept as filed.", confirmLabel: "Close period" })) void runAction(() => close.mutateAsync(p.id), "Period closed"); }}>Close</Button>}
                </td></tr>))}</tbody>
          </table>
        </TableWrap>)}
      {adding && <PeriodForm onClose={() => setAdding(false)} />}
      {addingCommon && <CommonPeriodsForm onClose={() => setAddingCommon(false)} />}
    </>
  );
}

function PeriodForm({ onClose }: { onClose: () => void }) {
  const [f, setF] = useState({ tax_type: "vat" as TaxType, frequency: "monthly", start_date: "", filing_due: "", payment_due: "", opening_balance: "", notes: "" });
  const [error, setError] = useState<string | null>(null);
  const create = useTaxAction(taxApi.createPeriod);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await create.mutateAsync({ ...f, filing_due: f.filing_due || null, payment_due: f.payment_due || null, opening_balance: f.opening_balance || null, notes: f.notes || null });
      onClose();
    } catch (err) { setError(errorText(err)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="xl" title="Add tax period" description="For a period before your registration's calendar, or a one-off obligation. The start is moved to the first day of its month, quarter or year."
      footer={<form onSubmit={submit}><FormFooter submitLabel="Add period" busy={create.isPending} onCancel={onClose} disabled={create.isPending || !f.start_date} /></form>}>
      <div className="grid gap-4 p-5 sm:grid-cols-2">
        <div className="sm:col-span-2"><ErrorNote error={error} /></div>
        <Field label="Tax" required><Select value={f.tax_type} onChange={(e) => setF({ ...f, tax_type: e.target.value as TaxType })}>{TAX_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
        <Field label="Length" required><Select value={f.frequency} onChange={(e) => setF({ ...f, frequency: e.target.value })}><option value="monthly">Month</option><option value="quarterly">Quarter</option><option value="annual">Year</option></Select></Field>
        <Field label="Starts" required><Input type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field>
        <Field label="Balance brought forward" hint="Owed (+) or credit (−) from before Pesaa"><Input type="number" step="0.01" value={f.opening_balance} onChange={(e) => setF({ ...f, opening_balance: e.target.value })} /></Field>
        <Field label="Return due"><Input type="date" value={f.filing_due} onChange={(e) => setF({ ...f, filing_due: e.target.value })} /></Field>
        <Field label="Payment due"><Input type="date" value={f.payment_due} onChange={(e) => setF({ ...f, payment_due: e.target.value })} /></Field>
        <Field label="Notes" className="sm:col-span-2"><Textarea rows={2} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} maxLength={2000} /></Field>
      </div>
    </Drawer>
  );
}

/** The calendars most businesses file on. Only the period lengths are set here: deadlines come from the registration or are typed in. */
const COMMON: { key: string; label: string; hint: string; tax_types: TaxType[]; frequency: "monthly" | "quarterly" | "annual" }[] = [
  { key: "vat-m", label: "VAT · monthly", hint: "12 periods", tax_types: ["vat"], frequency: "monthly" },
  { key: "vat-q", label: "VAT · quarterly", hint: "4 periods", tax_types: ["vat"], frequency: "quarterly" },
  { key: "paye-m", label: "PAYE · monthly", hint: "12 periods", tax_types: ["paye"], frequency: "monthly" },
  { key: "rssb-m", label: "RSSB · monthly", hint: "Employee and employer, 12 each", tax_types: ["rssb_employee", "rssb_employer"], frequency: "monthly" },
  { key: "wht-m", label: "Withholding tax · monthly", hint: "12 periods", tax_types: ["withholding"], frequency: "monthly" },
  { key: "cit-q", label: "Corporate income tax · quarterly", hint: "4 periods (instalments)", tax_types: ["corporate_income"], frequency: "quarterly" },
  { key: "cit-a", label: "Corporate income tax · annual", hint: "1 period", tax_types: ["corporate_income"], frequency: "annual" },
];

function CommonPeriodsForm({ onClose }: { onClose: () => void }) {
  const thisYear = new Date().getFullYear();
  const [picked, setPicked] = useState<string[]>(["vat-m"]);
  const [year, setYear] = useState(String(thisYear));
  const [filingDays, setFilingDays] = useState("");
  const [paymentDays, setPaymentDays] = useState("");
  const [error, setError] = useState<string | null>(null);
  const create = useTaxAction(taxApi.createCommonPeriods);
  const toggle = (key: string) => setPicked((p) => (p.includes(key) ? p.filter((k) => k !== key) : [...p, key]));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    // One request per period length; the server skips what already exists, so re-running is safe.
    const groups = new Map<string, TaxType[]>();
    for (const c of COMMON.filter((c) => picked.includes(c.key))) groups.set(c.frequency, [...(groups.get(c.frequency) ?? []), ...c.tax_types]);
    let created = 0, skipped = 0;
    try {
      for (const [frequency, tax_types] of groups) {
        const r = await create.mutateAsync({ tax_types, frequency, year: Number(year), filing_due_days: filingDays === "" ? null : Number(filingDays), payment_due_days: paymentDays === "" ? null : Number(paymentDays) });
        created += r.created; skipped += r.skipped;
      }
      toast(`${created} ${created === 1 ? "period" : "periods"} added${skipped ? `, ${skipped} already there` : ""}`, "success");
      onClose();
    } catch (err) { setError(errorText(err)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="xl" title="Add common periods" description="Create a whole year of tax periods at once. Periods that already exist, or overlap one of the same tax, are skipped."
      footer={<form onSubmit={submit}><FormFooter submitLabel="Add periods" busy={create.isPending} busyLabel="Adding…" onCancel={onClose} disabled={create.isPending || !picked.length} /></form>}>
      <div className="space-y-4 p-5">
        <ErrorNote error={error} />
        <fieldset>
          <legend className="mb-2 text-sm font-medium">Which calendars</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {COMMON.map((c) => (
              <label key={c.key} className={cn("flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition-colors", picked.includes(c.key) ? "border-accent bg-accent/5" : "border-border hover:bg-surface")}>
                <input type="checkbox" className="mt-0.5 size-4 accent-(--primary)" checked={picked.includes(c.key)} onChange={() => toggle(c.key)} />
                <span><span className="block text-sm font-medium">{c.label}</span><span className="block text-xs text-muted">{c.hint}</span></span>
              </label>))}
          </div>
        </fieldset>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Year" required><Select value={year} onChange={(e) => setYear(e.target.value)}>{[1, 0, -1, -2, -3].map((i) => <option key={i} value={thisYear + i}>{thisYear + i}</option>)}</Select></Field>
          <Field label="Return due (days after period end)" hint="Empty: from the tax's registration"><Input type="number" min={0} max={366} value={filingDays} onChange={(e) => setFilingDays(e.target.value)} placeholder="From registration" /></Field>
          <Field label="Payment due (days after period end)" hint="Empty: from the tax's registration"><Input type="number" min={0} max={366} value={paymentDays} onChange={(e) => setPaymentDays(e.target.value)} placeholder="From registration" /></Field>
        </div>
        <p className="rounded-lg bg-(--warning)/10 px-3 py-2 text-xs text-foreground">Pesaa doesn&apos;t fill in legal deadlines for you. Use the dates the tax authority gives you; they apply to every period added here.</p>
      </div>
    </Drawer>
  );
}
