"use client";
import { useState } from "react";
import Link from "next/link";
import { ArrowLeftRight, PackagePlus, Plus, Search, Star, Warehouse as WarehouseIcon } from "lucide-react";
import { useAuth } from "@/lib/auth";
import type { LocationKind, Warehouse } from "@/lib/api";
import { useSetupWarehouses, useWarehouseAction, useWarehouses } from "@/lib/api/hooks";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";
import { isPendingFor } from "@/lib/loadState";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { ReceiveStockDrawer, WarehouseEditor } from "@/components/inventory/WarehouseDrawers";
import { KIND_LABEL, failText } from "@/components/inventory/transfers";

const NO_BRANCH = "__none";

export default function WarehousesPage() {
  const { hasPermission } = useAuth();
  const { currencySymbol } = useAppConfig();
  const q = useWarehouses();
  const setup = useSetupWarehouses();
  const act = useWarehouseAction();
  const { confirm, dialog } = useConfirmDialog();
  const [editing, setEditing] = useState<Warehouse | "new" | null>(null);
  const [receiving, setReceiving] = useState<Warehouse | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [f, setF] = useState({ search: "", branch: "", kind: "", status: "" });
  const canManage = hasPermission("warehouses:create");
  const all = q.data?.items ?? [];
  const branches = [...new Map(all.map((w) => [w.branch_id ?? NO_BRANCH, w.branch_name ?? "No branch (shared)"])).entries()].sort((a, b) => a[1].localeCompare(b[1]));
  const term = f.search.trim().toLowerCase();
  const items = all.filter((w) => (!term || [w.name, w.code, w.branch_name, w.address].some((v) => v?.toLowerCase().includes(term)))
    && (!f.branch || (w.branch_id ?? NO_BRANCH) === f.branch) && (!f.kind || w.kind === f.kind) && (!f.status || (f.status === "active") === w.is_active));
  const filtered = !!(term || f.branch || f.kind || f.status);

  const run = (id: string, action: "activate" | "deactivate" | "make-default") => { setProblem(null); return act.mutateAsync({ id, action }).then(() => undefined, (e) => setProblem(failText(e))); };

  return (
    <div className="space-y-4">
      {dialog}
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0"><h1 className="pesaa-page-title">Warehouses</h1><p className="hidden truncate text-sm text-muted sm:block">Every branch&apos;s warehouses, stores and storage rooms. Together they hold all your stock.</p></div>
        {canManage && q.data?.enabled && <Button onClick={() => setEditing("new")}><Plus size={15} aria-hidden /> Add warehouse</Button>}
      </header>
      {problem && <p role="alert" className="rounded-lg border border-(--error)/30 bg-(--error)/5 px-3 py-2 text-sm text-(--error)">{problem}</p>}

      {q.isLoading || q.error ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} /> : !q.data?.enabled ? (
        <div className="flex flex-col items-center gap-3 rounded-xl border border-border bg-card px-4 py-12 text-center">
          <WarehouseIcon size={28} className="text-muted" aria-hidden />
          <h2 className="pesaa-card-title">Warehouses are not switched on yet</h2>
          <p className="max-w-md text-sm text-muted">Switching them on gives every branch its own warehouse and puts everything you have in stock now in a Main warehouse. Sales, purchases and stock keep working as today; from then on every movement is recorded by warehouse. This can&apos;t be switched off.</p>
          {canManage ? <Button disabled={setup.isPending} loading={setup.isPending} onClick={() => setup.mutate(undefined, { onError: (e) => setProblem(failText(e)) })}>Switch on warehouses</Button>
            : <p className="text-xs text-muted">Ask an owner or administrator to switch them on.</p>}
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[200px] flex-1 sm:max-w-xs"><Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
              <Input className="pl-9" aria-label="Search warehouses" placeholder="Name, code, branch or address" value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} /></div>
            <Select aria-label="Branch" className="w-auto" value={f.branch} onChange={(e) => setF({ ...f, branch: e.target.value })}><option value="">All branches</option>{branches.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</Select>
            <Select aria-label="Type" className="w-auto" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="">All types</option>{(Object.keys(KIND_LABEL) as LocationKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}</Select>
            <Select aria-label="Status" className="w-auto" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}><option value="">Any status</option><option value="active">Active</option><option value="inactive">Inactive</option></Select>
          </div>

          {items.length === 0 ? <TableState empty filtered={filtered} onClearFilters={() => setF({ search: "", branch: "", kind: "", status: "" })} title="No warehouses" /> : (
            <div className="rounded-xl border border-border bg-card">
              <TableScroll mobileLayout="cards" label="Warehouses">
                <table className="w-full min-w-[900px] text-left text-sm">
                  <thead className="text-xs text-muted"><tr>
                    <th scope="col" className="px-4 py-2.5 font-medium">Warehouse</th><th scope="col" className="px-4 py-2.5 font-medium">Branch</th><th scope="col" className="px-4 py-2.5 font-medium">Type</th>
                    <th scope="col" className="px-4 py-2.5 text-right font-medium">Products</th><th scope="col" className="px-4 py-2.5 text-right font-medium">Units</th><th scope="col" className="px-4 py-2.5 text-right font-medium">Value</th>
                    <th scope="col" className="px-4 py-2.5 font-medium">Status</th><th scope="col" className="px-4 py-2.5"><span className="sr-only">Actions</span></th>
                  </tr></thead>
                  <tbody className="divide-y divide-border">{items.map((w) => (
                    <tr key={w.id} className="align-top">
                      <td className="px-4 py-3"><span className="font-medium text-foreground">{w.name}</span>
                        {w.is_default && <span title="Stock with no other place to go (sales with no branch, older records) uses this warehouse" className="pesaa-badge pesaa-badge-neutral ml-2 gap-1 text-accent"><Star size={10} aria-hidden /> Default</span>}
                        <span className="block text-xs text-muted">{w.code}{w.address ? ` · ${w.address}` : ""}</span></td>
                      <td className="px-4 py-3">{w.branch_name ?? <span className="text-muted">Shared</span>}</td>
                      <td className="px-4 py-3"><span className="pesaa-badge pesaa-badge-neutral">{KIND_LABEL[w.kind] ?? "Warehouse"}</span>{w.kind === "store" && w.branch_name && <span className="block pt-1 text-xs text-muted">Branch sells from here</span>}</td>
                      <td className="px-4 py-3 text-right tabular-nums">{w.products.toLocaleString()}</td>
                      <td className="px-4 py-3 text-right font-semibold tabular-nums">{w.units_on_hand.toLocaleString()}</td>
                      <td className="px-4 py-3 text-right tabular-nums">{fmtMoney(w.stock_value ?? 0, currencySymbol)}</td>
                      <td className="px-4 py-3"><span className={`pesaa-badge ${w.is_active ? "pesaa-badge-success" : "pesaa-badge-neutral"}`}>{w.is_active ? "Active" : "Inactive"}</span></td>
                      <td className="px-4 py-3"><div className="flex flex-wrap justify-end gap-1.5">
                        {w.is_active && <Link href={`/inventory/stock-by-warehouse?warehouse=${w.id}`}><Button size="sm" variant="ghost">Stock</Button></Link>}
                        {canManage && w.is_active && <Link href={`/inventory/transfers?create=1&from_location=${w.id}`}><Button size="sm" variant="outline" aria-label={`Transfer from ${w.name}`}><ArrowLeftRight size={13} aria-hidden /> Transfer</Button></Link>}
                        {canManage && w.is_active && <Button size="sm" variant="outline" onClick={() => setReceiving(w)}><PackagePlus size={13} aria-hidden /> Receive</Button>}
                        {canManage && <Button size="sm" variant="outline" onClick={() => setEditing(w)}>Edit</Button>}
                        {canManage && w.is_active && !w.is_default && <Button size="sm" variant="ghost" loading={isPendingFor(act, w.id) && act.variables?.action === "make-default"} disabled={isPendingFor(act, w.id)} onClick={() => void run(w.id, "make-default")}>Make default</Button>}
                        {canManage && !w.is_default && <Button size="sm" variant="ghost" loading={isPendingFor(act, w.id) && act.variables?.action !== "make-default"} disabled={isPendingFor(act, w.id)} onClick={() => w.is_active
                          ? confirm({ title: `Deactivate ${w.name}?`, message: "It stops receiving and giving out stock. This is only possible once it holds no stock and has no unfinished transfers or counts.", confirmLabel: "Deactivate", danger: true, onConfirm: () => run(w.id, "deactivate") })
                          : void run(w.id, "activate")}>{w.is_active ? "Deactivate" : "Activate"}</Button>}
                      </div></td>
                    </tr>))}</tbody>
                </table>
              </TableScroll>
              <p className="border-t border-border px-4 py-3 text-xs text-muted">A branch sells from its own store first, then its warehouse. Storage is sold from only when the branch has nothing else: move stock to the store with a transfer.</p>
            </div>
          )}
        </>
      )}
      {editing && <WarehouseEditor initial={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
      {receiving && <ReceiveStockDrawer warehouse={receiving} onClose={() => setReceiving(null)} />}
    </div>
  );
}
