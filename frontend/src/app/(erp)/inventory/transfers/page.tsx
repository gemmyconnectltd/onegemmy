"use client";
import { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, Plus, Search } from "lucide-react";
import type { ApiStockTransfer } from "@/lib/api";
import { useDeleteTransfer, useProduct, useTransfers } from "@/lib/api/hooks";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";
import { useBulkSelection } from "@/lib/useBulkSelection";
import { Button } from "@/components/ui/Button";
import { BulkActionBar } from "@/components/ui/BulkActionBar";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Form";
import { PageLoader } from "@/components/ui/PageLoader";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { NewTransferDrawer, TransferStatusBadge, fmtQty, placeOf, transferUnits, useTransferRights, type TransferPrefill } from "@/components/inventory/transfers";

const TABS = [
  { id: "", label: "All" },
  { id: "pending", label: "Pending" },
  { id: "in_transit", label: "In transit" },
  { id: "completed", label: "Received" },
  { id: "cancelled", label: "Cancelled" },
] as const;

/** The one thing to do next on a transfer, shown on its row; everything else is on its page. */
function nextStep(t: ApiStockTransfer, rights: ReturnType<typeof useTransferRights>): { label: string; href: string } | null {
  if (t.status === "pending" && rights.canManage) return { label: "Dispatch", href: `/inventory/transfers/${t.id}` };
  if (rights.canReceive(t)) return { label: "Receive", href: `/inventory/transfers/${t.id}?receive=1` };
  return null;
}

function Place({ t, side }: { t: ApiStockTransfer; side: "from" | "to" }) {
  const p = placeOf(t, side);
  return <><span className="font-medium text-foreground">{p.name}</span>{p.branch && <span className="block text-xs text-muted">{p.branch}</span>}</>;
}

function TransfersContent({ prefill, create, initialStatus }: { prefill?: TransferPrefill; create: boolean; initialStatus: string }) {
  const router = useRouter();
  const rights = useTransferRights();
  const [status, setStatus] = useState(initialStatus);
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const [search, setSearch] = useState("");
  const [adding, setAdding] = useState(create);
  const query = useTransfers(1, 100, status || undefined, undefined, periodRange(period));
  const del = useDeleteTransfer();
  const { confirm, dialog } = useConfirmDialog();

  const term = search.trim().toLowerCase();
  const transfers = (query.data?.items ?? []).filter((t) => !term || [t.transfer_number, t.from_warehouse_name, t.to_warehouse_name, t.from_branch_name, t.to_branch_name, t.created_by_name, ...t.items.map((i) => i.product_name)]
    .some((v) => v?.toLowerCase().includes(term)));
  const bulk = useBulkSelection(transfers.filter((t) => t.status === "pending" && rights.canManage).map((t) => t.id));
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const filtered = !!term || !!status || period !== ALL_TIME;
  const clear = () => { setSearch(""); setStatus(""); setPeriod(ALL_TIME); };

  const confirmBulkDelete = () => confirm({
    title: "Delete transfers", message: `Delete ${bulk.count} pending transfer${bulk.count === 1 ? "" : "s"}? Nothing has moved yet, so no stock changes.`, confirmLabel: "Delete", danger: true,
    onConfirm: async () => { setBulkDeleting(true); await Promise.allSettled([...bulk.selected].map((id) => del.mutateAsync(id))); setBulkDeleting(false); bulk.clear(); },
  });
  const open = (t: ApiStockTransfer) => router.push(`/inventory/transfers/${t.id}`);

  return (
    <div className="space-y-4">
      {dialog}
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="pesaa-page-title">Transfers</h1>
          <p className="hidden truncate text-sm text-muted sm:block">Move stock between warehouses and branches. Stock arrives only when it is received.</p>
        </div>
        {rights.canManage && <Button onClick={() => setAdding(true)}><Plus size={15} aria-hidden /> New transfer</Button>}
      </header>

      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="Status" className="no-scrollbar flex gap-1.5 overflow-x-auto">
          {TABS.map((tab) => <button key={tab.id} type="button" role="tab" aria-selected={status === tab.id} onClick={() => { setStatus(tab.id); bulk.clear(); }}
            className={`whitespace-nowrap rounded-full border px-3 py-1.5 text-xs font-semibold focus-visible:outline-2 focus-visible:outline-accent ${status === tab.id ? "border-accent bg-accent/10 text-accent" : "border-border text-muted hover:text-foreground"}`}>{tab.label}</button>)}
        </div>
        <div className="relative min-w-[200px] flex-1 sm:max-w-xs sm:ml-auto">
          <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
          <Input className="pl-9" aria-label="Search transfers" placeholder="Reference, place, product or person" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <PeriodFilter value={period} onChange={setPeriod} label="Created" />
      </div>

      <BulkActionBar count={bulk.count} label="transfer" onDelete={confirmBulkDelete} onClear={bulk.clear} deleting={bulkDeleting} />

      {query.isLoading || (query.isError && !query.data) || transfers.length === 0 ? (
        <TableState loading={query.isLoading} error={query.isError ? query.error : undefined} onRetry={() => void query.refetch()} empty={transfers.length === 0}
          filtered={filtered} onClearFilters={clear} title="No transfers yet" hint="Create one to move stock between warehouses or branches."
          action={rights.canManage && !filtered ? <Button onClick={() => setAdding(true)}><Plus size={15} aria-hidden /> New transfer</Button> : undefined} />
      ) : (
        <div className="rounded-xl border border-border bg-card">
          <TableScroll mobileLayout="cards" label="Transfers">
            <table className="w-full min-w-[860px] text-left text-sm">
              <thead className="text-xs text-muted"><tr>
                <th scope="col" className="w-10 px-4 py-2.5"><span className="sr-only">Select</span></th>
                <th scope="col" className="px-2 py-2.5 font-medium">Reference</th>
                <th scope="col" className="px-4 py-2.5 font-medium">From</th>
                <th scope="col" className="w-6 px-0 py-2.5"><span className="sr-only">to</span></th>
                <th scope="col" className="px-4 py-2.5 font-medium">To</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Date</th>
                <th scope="col" className="px-4 py-2.5 text-right font-medium">Products</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Requested by</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Status</th>
                <th scope="col" className="px-4 py-2.5"><span className="sr-only">Next step</span></th>
              </tr></thead>
              <tbody className="divide-y divide-border">{transfers.map((t) => {
                const step = nextStep(t, rights);
                return (
                  <tr key={t.id} className={`cursor-pointer align-top hover:bg-surface/50 ${bulk.selected.has(t.id) ? "bg-accent/5" : ""}`}
                    onClick={(e) => { if (!(e.target as HTMLElement).closest("a,button,input")) open(t); }}>
                    <td className="px-4 py-3">{t.status === "pending" && rights.canManage && <input type="checkbox" aria-label={`Select ${t.transfer_number}`} checked={bulk.selected.has(t.id)} onChange={() => bulk.toggle(t.id)} className="h-4 w-4 rounded" />}</td>
                    <td className="px-2 py-3"><Link href={`/inventory/transfers/${t.id}`} className="font-mono text-sm font-semibold text-foreground hover:text-accent hover:underline">{t.transfer_number}</Link></td>
                    <td className="px-4 py-3"><Place t={t} side="from" /></td>
                    <td className="px-0 py-3 text-muted"><ArrowRight size={14} aria-hidden /></td>
                    <td className="px-4 py-3"><Place t={t} side="to" /></td>
                    <td className="whitespace-nowrap px-4 py-3 text-muted">{t.created_at ? new Date(t.created_at).toLocaleDateString() : "—"}</td>
                    <td className="px-4 py-3 text-right tabular-nums"><span className="font-medium text-foreground">{t.items.length}</span><span className="block text-xs text-muted">{fmtQty(transferUnits(t))} units</span></td>
                    <td className="px-4 py-3 text-muted">{t.created_by_name ?? "—"}</td>
                    <td className="px-4 py-3"><TransferStatusBadge status={t.status} /></td>
                    <td className="px-4 py-3 text-right">{step ? <Link href={step.href}><Button size="sm">{step.label}</Button></Link> : <Link href={`/inventory/transfers/${t.id}`}><Button size="sm" variant="ghost">View</Button></Link>}</td>
                  </tr>);
              })}</tbody>
            </table>
          </TableScroll>
          {(query.data?.total ?? 0) > (query.data?.items.length ?? 0) && <p className="border-t border-border px-4 py-2.5 text-xs text-muted">Showing the latest {query.data?.items.length}. Narrow the period to see older transfers.</p>}
        </div>
      )}

      <NewTransferDrawer open={adding} prefill={prefill} onClose={() => setAdding(false)} onCreated={(t) => { setAdding(false); router.push(`/inventory/transfers/${t.id}?created=${t.approval_request_id ? "approval" : "1"}`); }} />
    </div>
  );
}

function TransfersFromUrl() {
  const params = useSearchParams();
  const productId = params.get("product") || undefined;
  const product = useProduct(productId);
  if (productId && product.isLoading) return <PageLoader variant="page" />;
  const statusParam = params.get("status") || "";
  const initialStatus = ["pending", "in_transit", "completed", "cancelled"].includes(statusParam) ? statusParam : "";
  const prefill: TransferPrefill = {
    productId: product.data?.id, productName: product.data?.name, sku: product.data?.sku,
    fromBranch: params.get("from_branch") || undefined, fromLocation: params.get("from_location") || undefined, toBranch: params.get("to_branch") || undefined, quantity: Number(params.get("qty")) || undefined,
  };
  return <TransfersContent key={`${productId ?? "all"}:${initialStatus}`} prefill={prefill} create={params.get("create") === "1"} initialStatus={initialStatus} />;
}

export default function TransfersPage() {
  return <Suspense fallback={<PageLoader variant="page" />}><TransfersFromUrl /></Suspense>;
}
