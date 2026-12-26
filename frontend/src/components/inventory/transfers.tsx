"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useMemo, useRef, useState } from "react";
import { AlertCircle, ArrowDown, ArrowRight, Info, Trash2 } from "lucide-react";
import type { ApiStockTransfer, LocationKind, StockRow, TransferLocation } from "@/lib/api";
import { useCreateTransfer, useMyBranches, useProducts, useStockByWarehouse, useTransferDestinations, useTransferLocations, useWarehouses } from "@/lib/api/hooks";
import { PageLoader } from "@/components/ui/PageLoader";
import { useAuth } from "@/lib/auth";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select } from "@/components/ui/Form";
import { FormErrorSummary } from "@/components/ui/FormKit";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { TableScroll } from "@/components/ui/TableScroll";

// ── Shared labels ────────────────────────────────────────────────────────────

export const KIND_LABEL: Record<LocationKind, string> = { warehouse: "Warehouse", store: "Store", storage: "Storage" };
export const KIND_HINT: Record<LocationKind, string> = {
  warehouse: "Bulk stock. Sales use it when the branch has no store.",
  store: "The shop floor. The branch's sales take stock from here first.",
  storage: "A backroom or store room. Never sold from directly.",
};

/** The four statuses the system has. "Completed" is shown as Received: that is what it means for the people involved. */
export const TRANSFER_STATUS: Record<string, { label: string; tone: string }> = {
  pending: { label: "Pending", tone: "pesaa-badge-warning" },
  in_transit: { label: "In transit", tone: "pesaa-badge-neutral text-accent" },
  completed: { label: "Received", tone: "pesaa-badge-success" },
  cancelled: { label: "Cancelled", tone: "pesaa-badge-neutral" },
};

export function TransferStatusBadge({ status }: { status: string }) {
  const s = TRANSFER_STATUS[status] ?? { label: status.replace("_", " "), tone: "pesaa-badge-neutral" };
  return <span className={`pesaa-badge ${s.tone}`}>{s.label}</span>;
}

/** Where a transfer starts or ends: the location and its branch, or the branch alone for transfers between branches. */
export function placeOf(t: ApiStockTransfer, side: "from" | "to"): { name: string; branch: string | null } {
  const location = side === "from" ? t.from_warehouse_name : t.to_warehouse_name;
  const branch = side === "from" ? t.from_branch_name : t.to_branch_name;
  if (location) return { name: location, branch: branch && branch !== location ? branch : null };
  return { name: branch ?? "Main store", branch: null };
}

export const transferUnits = (t: ApiStockTransfer) => t.items.reduce((n, i) => n + Number(i.quantity), 0);
export const fmtQty = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 3 });
export const failText = (cause: unknown) => apiErrorMessage(cause, "That didn't work. Please try again.");

/** Branch staff only receive, and only transfers into their own branches; company-wide people do everything. */
export function useTransferRights() {
  const { user } = useAuth();
  const mine = user?.branchIds?.length ? user.branchIds : user?.branchId ? [user.branchId] : null;
  const limited = !!mine && !user?.isSuperuser;
  return {
    limited,
    canManage: !limited,
    canReceive: (t: ApiStockTransfer) => t.status === "in_transit" && (!limited || (!!t.to_branch_id && !!mine?.includes(t.to_branch_id))),
  };
}

// ── New transfer ─────────────────────────────────────────────────────────────

interface Line { key: string; productId: string; variantId: string | null; name: string; sku: string | null; unit: string | null; quantity: string; available: number | null }
export interface TransferPrefill { productId?: string; productName?: string; sku?: string | null; fromBranch?: string; fromLocation?: string; toBranch?: string; quantity?: number }

const SHARED = "__shared";
const ROUTE_KEY = "pesaa.transfer.route";
const lineKey = (productId: string, variantId: string | null) => `${productId}:${variantId ?? ""}`;

function rememberedRoute(): { from?: string; to?: string } {
  try { return JSON.parse(localStorage.getItem(ROUTE_KEY) ?? "{}") ?? {}; } catch { return {}; }
}

/** The location a branch normally works from: its store, else its default, else its first. */
function mainLocationOf(locations: TransferLocation[], branch: string): string {
  const own = locations.filter((l) => (l.branch_id ?? SHARED) === branch);
  return (own.find((l) => l.kind === "store") ?? own[0])?.id ?? "";
}

/**
 * One screen for a new transfer: the route (from → to), the products, and the summary with one action. Changing the route keeps
 * the products; what each can take is re-read from the new source. With warehouses off, transfers are between branches and are a
 * record only (the business keeps one stock figure), which the form says.
 */
export function NewTransferDrawer(props: { open: boolean; onClose: () => void; onCreated: (t: ApiStockTransfer) => void; prefill?: TransferPrefill }) {
  const warehouses = useWarehouses();
  const byLocation = !!warehouses.data?.enabled;
  const every = useTransferLocations({ enabled: props.open && byLocation });
  if (!props.open) return null;
  if (warehouses.isLoading || (byLocation && every.isLoading)) {
    return <Drawer open onClose={props.onClose} side="center" size="wide" title="New transfer"><PageLoader /></Drawer>;
  }
  const visible: TransferLocation[] = (warehouses.data?.items ?? []).filter((w) => w.is_active)
    .map((w) => ({ id: w.id, name: w.name, branch_id: w.branch_id, branch_name: w.branch_name, kind: w.kind ?? "warehouse" }));
  return <TransferForm {...props} byLocation={byLocation} visible={visible} destinations={every.data?.length ? every.data : visible} />;
}

/** The route's starting point: the product page's branches, else the last route used, else the branch being worked in. */
function initialRoute(byLocation: boolean, visible: TransferLocation[], destinations: TransferLocation[], prefill: TransferPrefill | undefined, working: string | null) {
  if (!byLocation) return { fromBranch: prefill?.fromBranch ?? "", fromLocation: "", toBranch: prefill?.toBranch ?? "", toLocation: "" };
  const last = prefill?.fromLocation ? { from: prefill.fromLocation } : prefill?.fromBranch || prefill?.toBranch ? {} : rememberedRoute();
  const lastFrom = visible.find((l) => l.id === last.from);
  const start = prefill?.fromBranch ?? lastFrom?.branch_id ?? working ?? visible[0]?.branch_id ?? SHARED;
  const fromBranch = visible.some((l) => (l.branch_id ?? SHARED) === start) ? start : (visible[0]?.branch_id ?? SHARED);
  const fromLocation = lastFrom && (lastFrom.branch_id ?? SHARED) === fromBranch ? lastFrom.id : mainLocationOf(visible, fromBranch);
  const lastTo = destinations.find((l) => l.id === last.to);
  if (prefill?.toBranch) return { fromBranch, fromLocation, toBranch: prefill.toBranch, toLocation: mainLocationOf(destinations, prefill.toBranch) };
  if (lastTo && lastTo.id !== fromLocation) return { fromBranch, fromLocation, toBranch: lastTo.branch_id ?? SHARED, toLocation: lastTo.id };
  return { fromBranch, fromLocation, toBranch: "", toLocation: "" };
}

function TransferForm({ onClose, onCreated, prefill, byLocation, visible, destinations }: {
  onClose: () => void; onCreated: (t: ApiStockTransfer) => void; prefill?: TransferPrefill; byLocation: boolean; visible: TransferLocation[]; destinations: TransferLocation[];
}) {
  const { activeBranchId, user } = useAuth();
  const myBranches = useMyBranches().data?.items ?? [];
  const branchTargets = useTransferDestinations({ enabled: !byLocation }).data ?? [];

  const branchesOf = (list: TransferLocation[]) => {
    const seen = new Map<string, string>();
    for (const l of list) seen.set(l.branch_id ?? SHARED, l.branch_name ?? "Shared (no branch)");
    return [...seen].map(([id, name]) => ({ id, name }));
  };

  const [start] = useState(() => initialRoute(byLocation, visible, destinations, prefill, activeBranchId ?? user?.branchId ?? null));
  const [fromBranch, setFromBranch] = useState(start.fromBranch);
  const [fromLocation, setFromLocation] = useState(start.fromLocation);
  const [toBranch, setToBranch] = useState(start.toBranch);
  const [toLocation, setToLocation] = useState(start.toLocation);
  const [lines, setLines] = useState<Line[]>(() => prefill?.productId ? [{ key: lineKey(prefill.productId, null), productId: prefill.productId, variantId: null, name: prefill.productName ?? "Product", sku: prefill.sku ?? null, unit: null, quantity: String(prefill.quantity && prefill.quantity > 0 ? prefill.quantity : 1), available: null }] : []);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const create = useCreateTransfer();
  const qtyRefs = useRef(new Map<string, HTMLInputElement>());

  // What the source holds: availability for every line, re-read whenever the source changes. Lines are kept.
  const source = useStockByWarehouse(1, { warehouse_id: fromLocation }, { enabled: byLocation && !!fromLocation }, 500);
  const held = useMemo(() => {
    const m = new Map<string, StockRow>();
    for (const r of source.data?.items ?? []) m.set(lineKey(r.product_id, r.variant_id), r);
    return m;
  }, [source.data]);
  const availableFor = (l: Line) => (byLocation ? (held.get(lineKey(l.productId, l.variantId))?.available ?? (source.data && source.data.total <= 500 ? 0 : l.available)) : l.available);

  // Product search: in the source location with warehouses on (so only what is there), the catalogue otherwise.
  const [query, setQuery] = useState("");
  const q = useDebouncedValue(query);
  const stockSearch = useStockByWarehouse(1, { warehouse_id: fromLocation, search: q || undefined }, { enabled: byLocation && !!fromLocation }, 25);
  const catalogue = useProducts(1, 25, q, true, { enabled: !byLocation });
  const options = byLocation
    ? (stockSearch.data?.items ?? []).filter((r) => r.available > 0).map((r) => ({ id: lineKey(r.product_id, r.variant_id), label: r.name, hint: `${r.sku ? `${r.sku} · ` : ""}${fmtQty(r.available)} ${r.unit ?? ""} available`.trim() }))
    : (catalogue.data?.items ?? []).filter((p) => !p.has_variants).map((p) => ({ id: lineKey(p.id, null), label: p.name, hint: `${p.sku ? `${p.sku} · ` : ""}${fmtQty(Number(p.stock))} in stock` }));

  function addProduct(id: string) {
    const [productId, variant] = id.split(":");
    const variantId = variant || null;
    const key = lineKey(productId, variantId);
    const row = byLocation ? stockSearch.data?.items.find((r) => lineKey(r.product_id, r.variant_id) === key) : undefined;
    const product = byLocation ? undefined : catalogue.data?.items.find((p) => p.id === productId);
    setLines((all) => all.some((l) => l.key === key) ? all : [...all, {
      key, productId, variantId, name: row?.name ?? product?.name ?? "Product", sku: row?.sku ?? product?.sku ?? null, unit: row?.unit ?? product?.unit?.abbreviation ?? product?.unit?.name ?? null,
      quantity: "1", available: row ? row.available : product ? Number(product.stock) : null,
    }]);
    setQuery(""); setDirty(true);
    // Straight to its quantity, so adding products is search, Enter, type the number.
    requestAnimationFrame(() => { const el = qtyRefs.current.get(key); el?.focus(); el?.select(); });
  }

  const rows = lines.map((l) => {
    const available = availableFor(l);
    const qty = Number(l.quantity);
    const problem = !(qty > 0) ? "Enter a quantity" : byLocation && available != null && qty > available ? `Only ${fmtQty(available)} available` : null;
    return { ...l, availableNow: available, qty, problem };
  });
  const units = rows.reduce((n, r) => n + (r.qty > 0 ? r.qty : 0), 0);
  const fromName = byLocation ? visible.find((l) => l.id === fromLocation)?.name : (myBranches.find((b) => b.id === fromBranch)?.name ?? "Main store");
  const toName = byLocation ? destinations.find((l) => l.id === toLocation)?.name : (branchTargets.find((b) => b.id === toBranch)?.name ?? myBranches.find((b) => b.id === toBranch)?.name ?? "Main store");
  const sameRoute = byLocation ? !!fromLocation && fromLocation === toLocation : fromBranch === toBranch;
  const routeReady = byLocation ? !!fromLocation && !!toLocation && !sameRoute : !sameRoute;
  const ready = routeReady && rows.length > 0 && rows.every((r) => !r.problem);

  async function submit() {
    setError(null);
    if (!routeReady) return setError(sameRoute ? "The source and destination must be different." : "Choose where the stock comes from and where it goes.");
    if (!rows.length) return setError("Add at least one product.");
    if (rows.some((r) => r.problem)) return setError("Fix the quantities marked in red.");
    try {
      const res = await create.mutateAsync({
        ...(byLocation ? { from_warehouse_id: fromLocation, to_warehouse_id: toLocation } : { from_branch_id: fromBranch || null, to_branch_id: toBranch || null }),
        notes: notes.trim() || null,
        items: rows.map((r) => ({ product_id: r.productId, variant_id: r.variantId, product_name: r.name, sku: r.sku, quantity: r.qty })),
      });
      if (byLocation) { try { localStorage.setItem(ROUTE_KEY, JSON.stringify({ from: fromLocation, to: toLocation })); } catch { /* a convenience only */ } }
      setDirty(false);
      onCreated((res as { data: ApiStockTransfer }).data);
    } catch (cause) { setError(failText(cause)); }
  }

  const fromBranches = branchesOf(visible);
  const toBranches = branchesOf(destinations);
  const locationsIn = (list: TransferLocation[], branch: string) => list.filter((l) => (l.branch_id ?? SHARED) === branch);
  const kindSuffix = (l: TransferLocation) => (l.kind !== "warehouse" ? ` · ${KIND_LABEL[l.kind]}` : "");

  const footer = (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="min-w-0 text-sm text-muted" aria-live="polite">
        {rows.length ? <><span className="font-semibold text-foreground">{rows.length}</span> product{rows.length === 1 ? "" : "s"} · <span className="font-semibold text-foreground">{fmtQty(units)}</span> units{fromName && toName ? <> · {fromName} → {toName}</> : null}</> : "No products yet"}
      </p>
      <div className="flex gap-2">
        <Button variant="secondary" onClick={onClose} disabled={create.isPending}>Cancel</Button>
        <Button onClick={() => void submit()} loading={create.isPending} disabled={!ready || create.isPending}>Create transfer</Button>
      </div>
    </div>
  );

  return (
    <Drawer open onClose={() => !create.isPending && onClose()} side="center" size="wide" title="New transfer" description="Choose the route, add the products, create." dirty={dirty} footer={footer}>
      <div className="space-y-5 p-4 sm:p-5">
        <FormErrorSummary errors={error} />

        {/* 1 · Route */}
        <section aria-labelledby="transfer-route" className="space-y-3">
          <h3 id="transfer-route" className="pesaa-card-title">1 · Route</h3>
          <div className="grid items-stretch gap-3 md:grid-cols-[1fr_auto_1fr]">
            <fieldset className="space-y-3 rounded-xl border border-border bg-surface/40 p-3">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-muted">From</legend>
              {byLocation ? <>
                <Field label="Branch"><Select value={fromBranch} onChange={(e) => { setFromBranch(e.target.value); setFromLocation(mainLocationOf(visible, e.target.value)); setDirty(true); }}>
                  {fromBranches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
                <Field label="Warehouse"><Select value={fromLocation} onChange={(e) => { setFromLocation(e.target.value); setDirty(true); }}>
                  {locationsIn(visible, fromBranch).map((l) => <option key={l.id} value={l.id}>{l.name}{kindSuffix(l)}</option>)}</Select></Field>
              </> : <Field label="Branch"><Select value={fromBranch} onChange={(e) => { setFromBranch(e.target.value); setDirty(true); }}>
                <option value="">Main store (no branch)</option>{myBranches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}
            </fieldset>
            <div className="flex items-center justify-center text-muted" aria-hidden><ArrowRight size={18} className="hidden md:block" /><ArrowDown size={18} className="md:hidden" /></div>
            <fieldset className="space-y-3 rounded-xl border border-border bg-surface/40 p-3">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-muted">To</legend>
              {byLocation ? <>
                <Field label="Branch"><Select value={toBranch} onChange={(e) => { const b = e.target.value; setToBranch(b); const own = locationsIn(destinations, b).filter((l) => l.id !== fromLocation); setToLocation((own.find((l) => l.kind === "store") ?? own[0])?.id ?? ""); setDirty(true); }}>
                  <option value="">Choose a branch…</option>{toBranches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
                <Field label="Warehouse"><Select value={toLocation} disabled={!toBranch} onChange={(e) => { setToLocation(e.target.value); setDirty(true); }}>
                  <option value="">{toBranch ? "Choose a warehouse…" : "Choose the branch first"}</option>
                  {locationsIn(destinations, toBranch).map((l) => <option key={l.id} value={l.id} disabled={l.id === fromLocation}>{l.name}{kindSuffix(l)}{l.id === fromLocation ? " (the source)" : ""}</option>)}</Select></Field>
              </> : <Field label="Branch"><Select value={toBranch} onChange={(e) => { setToBranch(e.target.value); setDirty(true); }}>
                <option value="">Main store (no branch)</option>{(branchTargets.length ? branchTargets : myBranches).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}
            </fieldset>
          </div>
          {sameRoute && <p role="alert" className="flex items-center gap-1.5 text-sm text-(--error)"><AlertCircle size={14} aria-hidden /> The source and destination must be different.</p>}
          {!byLocation && <p className="flex items-start gap-1.5 text-xs text-muted"><Info size={13} className="mt-0.5 shrink-0" aria-hidden /> Your business keeps one stock figure, so this records the move between branches without changing quantities. Switch on warehouses under Inventory › Warehouses to track stock per branch.</p>}
        </section>

        {/* 2 · Products */}
        <section aria-labelledby="transfer-products" className="space-y-3">
          <h3 id="transfer-products" className="pesaa-card-title">2 · Products</h3>
          <SearchSelect label="Add a product" value="" query={query} onQueryChange={setQuery} items={options.filter((o) => !lines.some((l) => l.key === o.id))}
            loading={byLocation ? stockSearch.isFetching : catalogue.isFetching} error={(byLocation ? stockSearch.isError : catalogue.isError) ? (byLocation ? stockSearch.error : catalogue.error) : undefined}
            onRetry={() => void (byLocation ? stockSearch.refetch() : catalogue.refetch())} onSelect={addProduct}
            placeholder={byLocation && !fromLocation ? "Choose the source first" : "Search by name or SKU, then press Enter"}
            emptyText={byLocation ? "Nothing matching is in stock at the source" : "No products match"} />
          {rows.length > 0 ? (
            <div className="rounded-xl border border-border">
              <TableScroll label="Products to transfer">
              <table className="w-full min-w-[520px] text-left text-sm">
                <thead className="bg-surface/60 text-xs text-muted"><tr>
                  <th scope="col" className="px-3 py-2 font-medium">Product</th>
                  {byLocation && <th scope="col" className="px-3 py-2 text-right font-medium">Available</th>}
                  <th scope="col" className="w-32 px-3 py-2 text-right font-medium">Quantity</th>
                  <th scope="col" className="px-3 py-2 font-medium">Unit</th>
                  <th scope="col" className="w-10 px-3 py-2"><span className="sr-only">Remove</span></th>
                </tr></thead>
                <tbody className="divide-y divide-border">{rows.map((r) => (
                  <tr key={r.key} className="align-top">
                    <td className="px-3 py-2"><span className="font-medium text-foreground">{r.name}</span>{r.sku && <span className="block text-xs text-muted">{r.sku}</span>}</td>
                    {byLocation && <td className="px-3 py-2 text-right tabular-nums text-muted">{r.availableNow == null ? "…" : fmtQty(r.availableNow)}</td>}
                    <td className="px-3 py-2">
                      <Input ref={(el) => { if (el) qtyRefs.current.set(r.key, el); else qtyRefs.current.delete(r.key); }} aria-label={`Quantity of ${r.name}`} aria-invalid={!!r.problem} inputMode="decimal"
                        value={r.quantity} onChange={(e) => { const v = e.target.value; setLines((all) => all.map((l) => l.key === r.key ? { ...l, quantity: v } : l)); setDirty(true); }}
                        className={`text-right tabular-nums ${r.problem ? "border-(--error)" : ""}`} />
                      {r.problem && <span className="mt-1 block text-right text-xs text-(--error)">{r.problem}</span>}
                    </td>
                    <td className="px-3 py-2 text-muted">{r.unit ?? "—"}</td>
                    <td className="px-1 py-1.5"><Button variant="ghost" size="sm" aria-label={`Remove ${r.name}`} onClick={() => setLines((all) => all.filter((l) => l.key !== r.key))}><Trash2 size={14} aria-hidden /></Button></td>
                  </tr>))}</tbody>
              </table>
              </TableScroll>
            </div>
          ) : <p className="rounded-xl border border-dashed border-border px-4 py-6 text-center text-sm text-muted">Search above to add products. Each one is added with a quantity of 1, ready to change.</p>}
        </section>

        {/* 3 · Review */}
        <section aria-labelledby="transfer-review" className="space-y-3">
          <h3 id="transfer-review" className="pesaa-card-title">3 · Review</h3>
          <dl className="grid grid-cols-2 gap-3 rounded-xl border border-border p-3 text-sm sm:grid-cols-4">
            <div><dt className="text-xs text-muted">From</dt><dd className="font-semibold text-foreground">{fromName ?? "—"}</dd></div>
            <div><dt className="text-xs text-muted">To</dt><dd className="font-semibold text-foreground">{toName ?? "—"}</dd></div>
            <div><dt className="text-xs text-muted">Products</dt><dd className="font-semibold tabular-nums text-foreground">{rows.length}</dd></div>
            <div><dt className="text-xs text-muted">Units</dt><dd className="font-semibold tabular-nums text-foreground">{fmtQty(units)}</dd></div>
          </dl>
          <Field label="Note (optional)"><Input maxLength={500} value={notes} placeholder="e.g. Weekly restock" onChange={(e) => { setNotes(e.target.value); setDirty(true); }} /></Field>
          {byLocation && <p className="text-xs text-muted">Nothing moves yet. Stock leaves the source when the transfer is dispatched and becomes available at the destination only when it is received.</p>}
        </section>
      </div>
    </Drawer>
  );
}
