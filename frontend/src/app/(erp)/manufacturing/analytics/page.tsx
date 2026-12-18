"use client";
import { useState } from "react";
import { ExportButton } from "@/components/ui/ExportButton";
import { Field, Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { useMfgReport, useProducts } from "@/lib/api/hooks";
import { MFG_REPORTS, manufacturingApi, type MfgFilters, type MfgReport } from "@/lib/api/manufacturing";
import { qty, useMoney } from "@/components/manufacturing/workflow";

type Row = Record<string, unknown>;
type Col = { key: string; label: string; kind?: "money" | "qty" | "pct" | "text" | "code" | "date" | "datetime" };

const TITLES: Record<MfgReport, string> = {
  performance: "Production orders", plan_vs_actual: "Plan vs actual", consumption: "Material consumption", wastage: "Wastage",
  issuance: "Issuance & returns", quality: "Quality inspections", rework: "Rework", wip: "Work in progress",
  costing: "Production costing", labour: "Labour & overheads", machines: "Resource utilisation", losses: "Production losses",
  made_at_sale: "Made when sold",
};
const HELP: Record<MfgReport, string> = {
  performance: "Every work order with its plan, output, yield and whether it ran late.",
  plan_vs_actual: "Completed work orders: planned against produced units, and estimated against actual cost.",
  consumption: "Each material: what the plan called for and what was really used, with wastage, damage and cost.",
  wastage: "Materials ranked by wastage and damage.",
  issuance: "Materials issued to work orders and returned from them.",
  quality: "Every inspection recorded, with its stage and result.",
  rework: "Rework orders: what was saved, what wasn't, and what reworking cost.",
  wip: "Open work orders: materials issued and used, value still in progress.",
  costing: "Completed work orders and what they cost: materials, labour, machines, overheads, per unit.",
  labour: "Labour, machine and overhead costs absorbed, by rate.",
  machines: "Hours planned and worked on each work centre against what it had available.",
  losses: "Rejected output and damaged materials, valued.",
  made_at_sale: "Products made when sold (refills): units sold, revenue without VAT, the materials' cost and the margin per unit; and the materials they used.",
};
const COST_REPORTS = new Set<MfgReport>(["costing", "labour", "losses", "plan_vs_actual", "wip", "made_at_sale"]);
const COLS: Record<MfgReport, Col[]> = {
  performance: [{ key: "order_number", label: "Order", kind: "code" }, { key: "product_name", label: "Product" }, { key: "status", label: "Status" },
    { key: "planned", label: "Planned", kind: "qty" }, { key: "good", label: "Good", kind: "qty" }, { key: "rejected", label: "Rejected", kind: "qty" },
    { key: "cancelled", label: "Cancelled", kind: "qty" }, { key: "yield_pct", label: "Yield", kind: "pct" }, { key: "scheduled_date", label: "Scheduled", kind: "date" }],
  plan_vs_actual: [{ key: "order_number", label: "Order", kind: "code" }, { key: "product_name", label: "Product" }, { key: "planned", label: "Planned", kind: "qty" },
    { key: "good", label: "Good", kind: "qty" }, { key: "yield_pct", label: "Yield", kind: "pct" }, { key: "estimated_cost", label: "Estimated cost", kind: "money" },
    { key: "total_cost", label: "Actual cost", kind: "money" }, { key: "cost_variance", label: "Variance", kind: "money" }],
  consumption: [{ key: "material", label: "Material" }, { key: "planned", label: "Planned", kind: "qty" }, { key: "consumed", label: "Used", kind: "qty" },
    { key: "wastage", label: "Wastage", kind: "qty" }, { key: "damaged", label: "Damaged", kind: "qty" }, { key: "returned", label: "Returned", kind: "qty" },
    { key: "variance", label: "Variance", kind: "qty" }, { key: "cost", label: "Cost", kind: "money" }],
  wastage: [{ key: "material", label: "Material" }, { key: "consumed", label: "Used", kind: "qty" }, { key: "wastage", label: "Wastage", kind: "qty" },
    { key: "damaged", label: "Damaged", kind: "qty" }, { key: "wastage_pct", label: "Wastage %", kind: "pct" }, { key: "orders", label: "Orders", kind: "qty" }],
  issuance: [{ key: "date", label: "When", kind: "datetime" }, { key: "order_number", label: "Order", kind: "code" }, { key: "material", label: "Material" },
    { key: "kind", label: "Movement" }, { key: "quantity", label: "Quantity", kind: "qty" }, { key: "cost", label: "Value", kind: "money" }, { key: "reason", label: "Note" }],
  quality: [{ key: "date", label: "When", kind: "datetime" }, { key: "batch_number", label: "Batch", kind: "code" }, { key: "order_number", label: "Order", kind: "code" },
    { key: "stage", label: "Stage" }, { key: "check", label: "Check" }, { key: "acceptable_range", label: "Expected" }, { key: "result_value", label: "Measured" },
    { key: "result", label: "Result" }],
  rework: [{ key: "order_number", label: "Rework order", kind: "code" }, { key: "product_name", label: "Product" }, { key: "batch_number", label: "Batch", kind: "code" },
    { key: "quantity", label: "Reworked", kind: "qty" }, { key: "saved", label: "Saved", kind: "qty" }, { key: "not_saved", label: "Not saved", kind: "qty" },
    { key: "status", label: "Status" }, { key: "rework_cost", label: "Rework cost", kind: "money" }],
  wip: [{ key: "order_number", label: "Order", kind: "code" }, { key: "product_name", label: "Product" }, { key: "stage", label: "Stage" },
    { key: "completed", label: "Made", kind: "qty" }, { key: "remaining", label: "To make", kind: "qty" }, { key: "materials_issued", label: "Issued", kind: "money" },
    { key: "wip_value", label: "In progress", kind: "money" }, { key: "accumulated_cost", label: "Cost so far", kind: "money" }],
  costing: [{ key: "order_number", label: "Order", kind: "code" }, { key: "product_name", label: "Product" }, { key: "good", label: "Good", kind: "qty" },
    { key: "material_cost", label: "Materials", kind: "money" }, { key: "labour_cost", label: "Labour", kind: "money" }, { key: "machine_cost", label: "Machines", kind: "money" },
    { key: "overhead_cost", label: "Overheads", kind: "money" }, { key: "total_cost", label: "Total", kind: "money" }, { key: "unit_cost", label: "Per unit", kind: "money" }],
  labour: [{ key: "kind", label: "Type" }, { key: "description", label: "Rate" }, { key: "basis", label: "Basis" }, { key: "quantity", label: "Hours / units", kind: "qty" },
    { key: "amount", label: "Amount", kind: "money" }, { key: "orders", label: "Orders", kind: "qty" }],
  machines: [{ key: "code", label: "Code", kind: "code" }, { key: "name", label: "Work centre" }, { key: "available_hours", label: "Available h", kind: "qty" },
    { key: "planned_hours", label: "Planned h", kind: "qty" }, { key: "planned_utilisation_pct", label: "Planned %", kind: "pct" },
    { key: "actual_hours", label: "Worked h", kind: "qty" }, { key: "actual_utilisation_pct", label: "Worked %", kind: "pct" }],
  losses: [{ key: "order_number", label: "Order", kind: "code" }, { key: "product_name", label: "Product" }, { key: "rejected", label: "Rejected", kind: "qty" },
    { key: "rejected_value", label: "Rejected value", kind: "money" }, { key: "damaged_material_value", label: "Damaged materials", kind: "money" },
    { key: "loss_value", label: "Total loss", kind: "money" }],
  made_at_sale: [{ key: "product_name", label: "Product" }, { key: "units_sold", label: "Sold", kind: "qty" }, { key: "revenue", label: "Revenue (excl. VAT)", kind: "money" },
    { key: "material_cost", label: "Materials", kind: "money" }, { key: "margin", label: "Margin", kind: "money" }, { key: "margin_per_unit", label: "Margin per unit", kind: "money" },
    { key: "margin_pct", label: "Margin %", kind: "pct" }],
};
const RIGHT = new Set(["money", "qty", "pct"]);
const PRODUCT_FILTERED = new Set<MfgReport>(["performance", "plan_vs_actual", "consumption", "wastage", "costing", "losses"]);
const STATUSES = ["draft", "submitted", "approved", "in_progress", "completed", "reconciled", "closed", "cancelled"];

/** Production reports, aggregated and paged on the server (the period is when output was completed), with an Excel export. */
export default function ManufacturingReportsPage() {
  const { hasPermission } = useAuth();
  const reports = MFG_REPORTS.filter((r) => (!COST_REPORTS.has(r) || hasPermission("costing:read")) && (r !== "quality" || hasPermission("quality:read")));
  const [kind, setKind] = useState<MfgReport>("performance");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [filters, setFilters] = useState<MfgFilters>({});
  const productsQ = useProducts(1, 500);
  const applied = PRODUCT_FILTERED.has(kind) ? filters : { from: filters.from, to: filters.to };
  const q = useMfgReport(kind, page, pageSize, applied);
  const money = useMoney();
  const rows = (q.data?.items ?? []) as Row[];
  const summary = (q.data as { summary?: Row } | undefined)?.summary;
  const cols = COLS[kind];
  const set = (patch: MfgFilters) => { setFilters((f) => ({ ...f, ...patch })); setPage(1); };

  const text = (row: Row, col: Col): string => {
    const v = row[col.key];
    if (v == null || v === "") return "—";
    if (col.kind === "money") return money(v as string);
    if (col.kind === "qty") return qty(v as number);
    if (col.kind === "pct") return `${v}%`;
    if (col.kind === "datetime") return new Date(String(v)).toLocaleString();
    if (["kind", "basis", "status", "stage", "result"].includes(col.key)) return String(v).replace(/_/g, " ");
    return String(v);
  };
  const exportAll = async () => {
    const all: Row[] = [];
    for (let p = 1; ; p += 1) {
      const r = await manufacturingApi.getReport(kind, p, 500, applied);
      all.push(...(r.data.items as Row[]));
      if (all.length >= r.data.total || r.data.items.length === 0) break;
    }
    return { filename: `manufacturing-${TITLES[kind]}`, headers: cols.map((c) => c.label), rows: all.map((row) => cols.map((c) => text(row, c))) };
  };

  return (
    <div className="space-y-6">
      <div className="pesaa-responsive-toolbar flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="pesaa-page-title text-foreground">Manufacturing reports</h1>
          <p className="mt-0.5 text-sm text-muted">{HELP[kind]}</p>
        </div>
        <ExportButton build={exportAll} disabled={!rows.length} />
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="From"><Input type="date" value={filters.from ?? ""} onChange={(e) => set({ from: e.target.value || undefined })} /></Field>
        <Field label="To"><Input type="date" value={filters.to ?? ""} onChange={(e) => set({ to: e.target.value || undefined })} /></Field>
        {PRODUCT_FILTERED.has(kind) && (
          <>
            <Field label="Product">
              <Select value={filters.product_id ?? ""} onChange={(e) => set({ product_id: e.target.value || undefined })}>
                <option value="">All products</option>
                {(productsQ.data?.items ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </Field>
            {kind === "performance" && (
              <Field label="Status">
                <Select value={filters.status ?? ""} onChange={(e) => set({ status: e.target.value || undefined })}>
                  <option value="">Any status</option>
                  {STATUSES.map((st) => <option key={st} value={st}>{st.replace("_", " ")}</option>)}
                </Select>
              </Field>
            )}
          </>
        )}
      </div>

      <div role="tablist" aria-label="Report" className="flex flex-wrap gap-1 border-b border-border">
        {reports.map((r) => (
          <button key={r} role="tab" aria-selected={kind === r} onClick={() => { setKind(r); setPage(1); }}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${kind === r ? "border-accent text-accent" : "border-transparent text-muted hover:text-foreground"}`}>
            {TITLES[r]}
          </button>
        ))}
      </div>

      {summary && Object.keys(summary).length > 0 && kind !== "machines" && (
        <p className="text-sm text-muted">
          {Object.entries(summary).filter(([, v]) => v != null && !Array.isArray(v)).map(([k, v]) =>
            `${k.replace(/_/g, " ")}: ${/cost|value|labour|machine|overhead|issued|returned|revenue|margin/.test(k) ? money(v as string) : k.endsWith("pct") ? `${v}%` : qty(v as number)}`).join(" · ")}
        </p>
      )}
      {kind === "made_at_sale" && Array.isArray(summary?.materials_used) && (summary.materials_used as { material: string; quantity: number }[]).length > 0 && (
        <p className="text-sm text-muted">Materials used: {(summary.materials_used as { material: string; quantity: number }[]).map((m) => `${m.material} ${qty(m.quantity)}`).join(" · ")}</p>
      )}

      <div className="overflow-hidden rounded-xl border border-border bg-card">
        {q.isLoading || (q.isError && !q.data) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : rows.length === 0 ? (
          <TableState empty title="Nothing to report for this period" hint="Recorded production appears here." />
        ) : (
          <TableScroll label={TITLES[kind]}><table className="w-full min-w-[720px]">
            <thead><tr className="text-left">{cols.map((c) => <th key={c.key} className={`px-4 py-3 ${RIGHT.has(c.kind ?? "") ? "text-right" : ""}`}>{c.label}</th>)}</tr></thead>
            <tbody className="divide-y divide-border">
              {rows.map((row, i) => (
                <tr key={String(row.id ?? row.product_id ?? `${row.description}-${i}`)}>
                  {cols.map((c) => (
                    <td key={c.key} className={`px-4 py-3 text-sm ${RIGHT.has(c.kind ?? "") ? "text-right tabular-nums" : ""} ${c.kind === "code" ? "font-mono" : ""}`}>
                      {text(row, c)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
        <Pagination page={page} pageSize={pageSize} total={q.data?.total ?? 0} onPageChange={setPage}
          onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="rows" className="border-t border-border" />
      </div>
    </div>
  );
}
