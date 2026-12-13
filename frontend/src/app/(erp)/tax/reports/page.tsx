"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Field, Select } from "@/components/ui/Form";
import { ExportButton } from "@/components/ui/ExportButton";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { TableWrap } from "@/components/ui/Table";
import { Empty, FilterBar, Panel, PeriodField, TaxPageHeader, useTaxMoney, TAX_TABLE } from "@/components/tax/shared";
import { useTaxReport, useTaxReportList } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";
import { periodRange, type PeriodValue } from "@/lib/period";

export default function TaxReportsPage() {
  const money = useTaxMoney();
  const router = useRouter();
  const params = useSearchParams();
  const { hasPermission } = useAuth();
  const list = useTaxReportList();
  const kind = params.get("kind") ?? list.data?.[0]?.key ?? "";
  const [period, setPeriod] = useState<PeriodValue>({ key: "year" });
  const range = periodRange(period);
  const q = useTaxReport(kind, range.from, range.to);
  if (list.isError) return <LoadError title="Could not load tax reports" error={list.error} onRetry={() => list.refetch()} />;
  const r = q.data;
  const cell = (value: string | number | null | undefined, numeric: boolean) => (value === null || value === undefined || value === "" ? "—" : numeric ? money(value) : String(value));

  return (
    <>
      <TaxPageHeader title="Tax Reports" description="Figures straight from the tax ledger, payments, returns and adjustments. Branch-limited users only see the reports for their branches.">
        {r && hasPermission("tax_ledger:export") && <ExportButton build={async () => ({
          filename: `tax-${kind}`, headers: r.columns.map((c) => c.label),
          rows: r.rows.map((row) => r.columns.map((c) => (c.numeric && row[c.key] !== null && row[c.key] !== undefined ? Number(row[c.key]) : (row[c.key] ?? null)))),
        })} />}
      </TaxPageHeader>
      <FilterBar>
        <Field label="Report">
          <Select value={kind} onChange={(e) => router.replace(`/tax/reports?kind=${e.target.value}`)} disabled={!list.data}>
            {list.data?.map((k) => <option key={k.key} value={k.key}>{k.title}</option>)}
          </Select>
        </Field>
        <PeriodField label="Dates" value={period} onChange={setPeriod} clearable={false} />
      </FilterBar>
      {q.isError ? <LoadError title="Could not load this report" error={q.error} onRetry={() => q.refetch()} /> : !r ? <Skeleton className="h-64" /> : (
        <Panel title={r.title} description={`${r.rows.length} ${r.rows.length === 1 ? "row" : "rows"}`} flush>
          {!r.rows.length ? <Empty>Nothing to report for these dates.</Empty> : (
            <TableWrap className={`rounded-none border-0 ${TAX_TABLE}`}>
              <table>
                <thead><tr>{r.columns.map((c) => <th key={c.key} className={c.numeric ? "text-right" : undefined}>{c.label}</th>)}</tr></thead>
                <tbody>{r.rows.map((row, i) => (
                  <tr key={i}>{r.columns.map((c) => <td key={c.key} className={c.numeric ? "text-right tabular-nums" : undefined}>{cell(row[c.key], c.numeric)}</td>)}</tr>))}</tbody>
                {r.totals && (
                  <tfoot><tr className="font-semibold">{r.columns.map((c, i) => (
                    <td key={c.key} className={c.numeric ? "text-right tabular-nums" : undefined}>{i === 0 ? "Total" : c.key in r.totals! ? money(r.totals![c.key]) : ""}</td>))}</tr></tfoot>)}
              </table>
            </TableWrap>)}
        </Panel>)}
    </>
  );
}
