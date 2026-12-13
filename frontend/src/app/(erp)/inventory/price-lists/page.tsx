"use client";

import { useMemo, useRef, useState } from "react";
import { Download, Search, Upload } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useImportPrices, usePriceList, useSavePrices } from "@/lib/api/hooks";
import { pricesApi, type ApiPriceLine, type PriceCell, type PriceChangeInput, type PriceImportResult } from "@/lib/api/prices";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";
import { askConfirm, toast } from "@/lib/feedback";
import type { PriceOrigin } from "@/lib/pricing";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { useWholesaleEnabled } from "@/lib/wholesale";
import { cn } from "@/lib/utils";

type Mode = "retail" | "wholesale";
type Edit = { amount: string; min: string };
const DEFAULT = "";
const keyOf = (line: ApiPriceLine, mode: Mode, branch: string) => `${line.product_id}:${line.packaging_id ?? "unit"}:${mode}:${branch}`;
const SOURCE: Record<PriceOrigin, [string, string]> = {
  branch: ["Branch", "pesaa-badge pesaa-badge-success"],
  default: ["Default", "pesaa-badge pesaa-badge-neutral"],
  derived: ["From base units", "pesaa-badge pesaa-badge-warning"],
};

function SourceBadge({ source }: { source: PriceOrigin | null }) {
  if (!source) return <span className="text-[11px] text-muted">No price</span>;
  const [label, cls] = SOURCE[source];
  return <span className={cls}>{label}</span>;
}

/** One price at this level: empty follows the default (or the base units × size for a package), shown faintly. */
function PriceInput({ cell, edit, label, locked, wholesale, onChange }: {
  cell: PriceCell; edit?: Edit; label: string; locked: boolean; wholesale: boolean; onChange: (e: Edit) => void;
}) {
  const value = edit ?? { amount: cell.own == null ? "" : String(cell.own), min: cell.min == null || cell.own == null ? "" : String(cell.min) };
  return (
    <div className="flex min-w-[10rem] flex-col gap-1">
      <div className="flex items-center gap-2">
        <Input aria-label={label} inputMode="decimal" className={cn("h-8 w-28 text-right tabular-nums", edit && "border-accent")} disabled={locked}
          placeholder={cell.amount == null ? "—" : String(cell.amount)} value={value.amount}
          onChange={(e) => onChange({ ...value, amount: e.target.value.replace(/[^\d.]/g, "") })} />
        <SourceBadge source={cell.source} />
      </div>
      {wholesale && (
        <label className="flex items-center gap-1.5 text-[11px] text-muted">
          From
          <Input aria-label={`${label}: least quantity`} inputMode="decimal" className="h-7 w-16 text-right tabular-nums" disabled={locked || value.amount === ""}
            placeholder={cell.min == null ? "1" : String(cell.min)} value={value.min} onChange={(e) => onChange({ ...value, min: e.target.value.replace(/[^\d.]/g, "") })} />
        </label>
      )}
    </div>
  );
}

export default function PriceListsPage() {
  const { currencySymbol } = useAppConfig();
  const wholesaleOn = useWholesaleEnabled();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [search, setSearch] = useState("");
  const [branch, setBranch] = useState(DEFAULT);
  const term = useDebouncedValue(search.trim());
  const q = usePriceList(page, pageSize, branch || null, term || undefined);
  const save = useSavePrices();
  const importer = useImportPrices();
  const [edits, setEdits] = useState<Record<string, { line: ApiPriceLine; mode: Mode; branch: string; edit: Edit }>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const [checked, setChecked] = useState<{ file: File; result: PriceImportResult } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const data = q.data;
  const rows = data?.items ?? [];
  const branches = data?.summary.branches ?? [];
  const editable = data?.summary.editable ?? false;
  const changes = useMemo(() => Object.values(edits), [edits]);

  const pickBranch = async (next: string) => {
    if (changes.length && !(await askConfirm({ title: "Discard unsaved prices?", message: `${changes.length} price change${changes.length === 1 ? "" : "s"} not saved yet.`, confirmLabel: "Discard", danger: true }))) return;
    setEdits({});
    setBranch(next);
    setPage(1);
  };

  const submit = async () => {
    setProblem(null);
    const body: PriceChangeInput[] = [];
    for (const { line, mode, branch: b, edit } of changes) {
      const amount = edit.amount.trim() === "" ? null : Number(edit.amount);
      const min = edit.min.trim() === "" ? null : Number(edit.min);
      if (amount != null && !(amount > 0)) return setProblem(`${line.name} (${line.unit_name}): a price must be more than zero, or empty to follow the default.`);
      body.push({ product_id: line.product_id, packaging_id: line.packaging_id, branch_id: b || null, mode, amount, wholesale_min_qty: mode === "wholesale" ? min : null });
    }
    try {
      const done = await save.mutateAsync(body);
      setEdits({});
      toast(done.message, "success");
    } catch (cause) {
      setProblem((cause as { detail?: string })?.detail ?? "The prices weren't saved. Please try again.");
    }
  };

  const check = async (file: File) => {
    try {
      const done = await importer.mutateAsync({ file, apply: false });
      setChecked({ file, result: done.data });
    } catch (cause) {
      toast((cause as { detail?: string })?.detail ?? "The file couldn't be read.", "error");
    } finally {
      if (fileInput.current) fileInput.current.value = "";
    }
  };
  const apply = async () => {
    if (!checked) return;
    try {
      const done = await importer.mutateAsync({ file: checked.file, apply: true });
      if (done.data.errors.length) setChecked({ ...checked, result: done.data });
      else {
        setChecked(null);
        toast(done.message, "success");
      }
    } catch (cause) {
      toast((cause as { detail?: string })?.detail ?? "The prices weren't saved.", "error");
    }
  };

  const branchName = branch ? branches.find((b) => b.id === branch)?.name ?? "This branch" : "Business default";
  const fmt = (n: number | null) => (n == null ? "—" : fmtMoney(n, currencySymbol));

  return (
    <div className="min-w-0 space-y-4 md:space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-3 pesaa-responsive-toolbar">
        <div className="min-w-0">
          <h1 className="pesaa-page-title text-foreground">Price lists</h1>
          <p className="mt-0.5 text-sm text-muted">What the till charges for each product and package, in each branch, and where each price comes from. Leave a price empty to follow the default.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => void pricesApi.exportCsv()}><Download size={15} aria-hidden />Export CSV</Button>
          <Button variant="outline" onClick={() => fileInput.current?.click()} loading={importer.isPending && !checked}><Upload size={15} aria-hidden />Import CSV</Button>
          <input ref={fileInput} type="file" accept=".csv,text/csv" className="sr-only" aria-label="Choose a price CSV file" onChange={(e) => { const f = e.target.files?.[0]; if (f) void check(f); }} />
          <Button onClick={() => void submit()} disabled={!changes.length} loading={save.isPending}>Save{changes.length ? ` ${changes.length} change${changes.length === 1 ? "" : "s"}` : ""}</Button>
        </div>
      </header>

      {problem && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{problem}</p>}

      <div className="min-w-0 overflow-hidden rounded-xl border border-border bg-card">
        <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
          <div className="relative w-full sm:max-w-xs">
            <Search size={14} aria-hidden className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <Input aria-label="Search products" placeholder="Product name, SKU or barcode" className="pl-9" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
          </div>
          <Select aria-label="Prices in" className="w-full sm:w-56" value={branch} onChange={(e) => void pickBranch(e.target.value)}>
            <option value={DEFAULT}>Business default</option>
            {data?.summary.branch_pricing && branches.map((b) => <option key={b.id} value={b.id}>{b.name}{b.editable ? "" : " (view only)"}</option>)}
          </Select>
          <p className="flex flex-wrap items-center gap-2 text-[11px] text-muted sm:ml-auto">
            <span className="pesaa-badge pesaa-badge-success">Branch</span><span className="pesaa-badge pesaa-badge-neutral">Default</span><span className="pesaa-badge pesaa-badge-warning">From base units</span>
          </p>
        </div>
        {!editable && data && <p className="border-b border-border bg-surface px-4 py-2 text-xs text-muted">You can see {branchName.toLowerCase() === "business default" ? "the default prices" : `prices in ${branchName}`} but not change them.</p>}

        {q.isLoading || q.error || !data ? <div className="p-4"><TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} /></div>
          : !rows.length ? <div className="p-4"><TableState empty filtered={!!term} onClearFilters={() => setSearch("")} title="No products yet" hint="Add products in Inventory → Products first." /></div>
          : <>
            <TableScroll label={`Prices: ${branchName}`}>
              <table className="w-full text-sm" style={{ minWidth: wholesaleOn ? 860 : 640 }}>
                <thead><tr>
                  <th scope="col" className="text-left">Product</th>
                  <th scope="col" className="text-left">Sold as</th>
                  <th scope="col" className="text-left">Retail</th>
                  {wholesaleOn && <th scope="col" className="text-left">Wholesale<span className="block text-[11px] font-normal normal-case text-muted">From = least quantity, in that unit</span></th>}
                </tr></thead>
                <tbody>{rows.map((line) => (
                  <tr key={`${line.product_id}:${line.packaging_id ?? "unit"}`} className="align-top">
                    <td>
                      {line.packaging_id ? <span className="block pl-4 text-xs text-muted">↳ {line.name}</span> : <>
                        <span className="block max-w-[260px] truncate font-semibold text-foreground">{line.name}</span>
                        <span className="font-mono text-xs text-muted">{line.sku ?? "No SKU"}</span>
                      </>}
                    </td>
                    <td>
                      <span className="font-medium text-foreground">{line.unit_name}</span>
                      {line.packaging_id && <span className="block text-xs text-muted">{line.units_per_package} {line.base_unit} per package</span>}
                    </td>
                    {(wholesaleOn ? (["retail", "wholesale"] as Mode[]) : (["retail"] as Mode[])).map((mode) => {
                      const k = keyOf(line, mode, branch);
                      return <td key={mode}>
                        <PriceInput cell={line[mode]} edit={edits[k]?.edit} label={`${line.name}, ${line.unit_name}, ${mode} price in ${branchName}`} locked={!editable} wholesale={mode === "wholesale"}
                          onChange={(edit) => { setProblem(null); setEdits((all) => ({ ...all, [k]: { line, mode, branch, edit } })); }} />
                        {line[mode].amount != null && line[mode].own == null && <span className="mt-1 block text-[11px] text-muted">Till charges {fmt(line[mode].amount)}</span>}
                      </td>;
                    })}
                  </tr>
                ))}</tbody>
              </table>
            </TableScroll>
            <Pagination page={page} pageSize={pageSize} total={data.total} onPageChange={setPage} onPageSizeChange={(s) => { setPageSize(s); setPage(1); }} itemLabel="lines" />
          </>}
      </div>

      <Drawer open={!!checked} onClose={() => setChecked(null)} side="center" size="lg" title="Import prices"
        description={checked ? `${checked.file.name}: ${checked.result.valid} of ${checked.result.lines} lines ready` : undefined}
        footer={<div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => setChecked(null)}>Cancel</Button>
          <Button onClick={() => void apply()} disabled={!checked || !!checked.result.errors.length || !checked.result.valid} loading={importer.isPending}>
            Save {checked?.result.valid ?? 0} prices
          </Button>
        </div>}>
        {checked && (checked.result.errors.length ? <div className="space-y-2">
          <p className="text-sm text-foreground">Nothing is saved until every line is right. Fix these lines in the file and import it again:</p>
          <ul className="max-h-80 space-y-1 overflow-auto rounded-lg border border-border p-3 text-sm">
            {checked.result.errors.map((e) => <li key={e.line}><span className="font-mono text-xs text-muted">Line {e.line}</span> · {e.error}</li>)}
          </ul>
        </div> : <p className="text-sm text-foreground">Every line is right. Columns: sku, package (empty = the base unit), branch (empty = the default), mode, amount (empty clears that price), wholesale_min_qty.</p>)}
      </Drawer>
    </div>
  );
}
