"use client";
import { apiErrorMessage, fieldErrorsOf } from "@/lib/api/errors";
import { batchProblems, newBatch, toBatchInput, useBatchExpiryOn, type BatchDraft } from "@/lib/batches";
import { BatchLines, MONTH_ONLY_HINT } from "@/components/inventory/BatchLines";
import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import type { LocationKind, Warehouse } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { KIND_HINT, KIND_LABEL } from "@/components/inventory/transfers";
import { useCreateWarehouse, useMyBranches, useProducts, useReceiveStock, useSalesTeam, useUpdateWarehouse } from "@/lib/api/hooks";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, FormSection } from "@/components/ui/FormKit";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useDebouncedValue } from "@/lib/useDebouncedValue";

const fail = (cause: unknown) => apiErrorMessage(cause, "That didn't work. Please try again.");

/** Create or edit a stock location in one short step: branch, name and type. The rest (code, manager, address) is optional and folded
 *  away; a new location's code is the next free WH-number. */
export function WarehouseEditor({ initial, onClose }: { initial?: Warehouse; onClose: () => void }) {
  const branches = useMyBranches().data?.items ?? [];
  const { activeBranchId } = useAuth();
  const team = (useSalesTeam().data ?? []).filter((m) => m.active !== false);
  const create = useCreateWarehouse();
  const update = useUpdateWarehouse();
  const [name, setName] = useState(initial?.name ?? "");
  const [kind, setKind] = useState<LocationKind>(initial?.kind ?? "store");
  const [code, setCode] = useState(initial?.code ?? "");
  const [branch, setBranch] = useState(initial ? initial.branch_id ?? "" : activeBranchId ?? "");
  const [manager, setManager] = useState(initial?.manager_id ?? "");
  const [address, setAddress] = useState(initial?.address ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [error, setError] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const busy = create.isPending || update.isPending;
  const t = <T,>(set: (v: T) => void) => (v: T) => { set(v); setDirty(true); };
  const branchName = branches.find((b) => b.id === branch)?.name;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!name.trim()) return setError("Give the warehouse a name.");
    const data = { name: name.trim(), kind, code: code.trim() || null, branch_id: branch || null, manager_id: manager || null, address: address.trim() || null, description: description.trim() || null };
    try { if (initial) await update.mutateAsync({ id: initial.id, data }); else await create.mutateAsync(data); setDirty(false); onClose(); }
    catch (cause) { setError(fail(cause)); }
  }
  return (
    <Drawer open onClose={() => !busy && onClose()} side="center" size="xl" title={initial ? `Edit ${initial.name}` : "Add warehouse"} description="A place in a branch where stock is kept: a warehouse, a store or a storage room." dirty={dirty}>
      <form onSubmit={submit} className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={error} />
        <fieldset disabled={busy} className="space-y-4">
          <Field label="Branch" hint={branch ? undefined : "A shared warehouse serves branches that have none of their own."}><Select value={branch} onChange={(e) => t(setBranch)(e.target.value)}><option value="">No branch (shared)</option>{branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
          <Field label="Name" required><Input required autoFocus maxLength={150} value={name} placeholder={branchName ? `e.g. ${branchName} shop floor` : "e.g. Main warehouse"} onChange={(e) => t(setName)(e.target.value)} /></Field>
          <div role="radiogroup" aria-label="Type" className="space-y-1.5">
            <p className="pesaa-label">Type</p>
            <div className="grid gap-2 sm:grid-cols-3">{(Object.keys(KIND_LABEL) as LocationKind[]).map((k) => (
              <label key={k} className={`flex cursor-pointer flex-col gap-0.5 rounded-lg border p-2.5 text-sm has-focus-visible:outline-2 has-focus-visible:outline-accent ${kind === k ? "border-accent bg-accent/5" : "border-border hover:bg-surface"}`}>
                <span className="flex items-center gap-2 font-semibold text-foreground"><input type="radio" name="location-kind" value={k} checked={kind === k} onChange={() => t(setKind)(k)} className="accent-(--primary)" />{KIND_LABEL[k]}</span>
                <span className="text-xs text-muted">{KIND_HINT[k]}</span>
              </label>))}</div>
          </div>
          <details className="group rounded-lg border border-border" open={!!initial && !!(initial.manager_id || initial.address || initial.description)}>
            <summary className="cursor-pointer select-none px-3 py-2.5 text-sm font-semibold text-foreground">More settings <span className="font-normal text-muted">(optional)</span></summary>
            <div className="space-y-4 border-t border-border p-3">
              <Field label="Code" hint={initial ? "Unique in your business." : "Leave empty to use the next WH number."}><Input maxLength={30} value={code} onChange={(e) => t(setCode)(e.target.value)} placeholder="Automatic" /></Field>
              <Field label="Responsible person"><Select value={manager} onChange={(e) => t(setManager)(e.target.value)}><option value="">Nobody yet</option>{team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</Select></Field>
              <Field label="Address or directions"><Input maxLength={500} value={address} onChange={(e) => t(setAddress)(e.target.value)} /></Field>
              <Field label="Description"><Textarea rows={2} maxLength={2000} value={description} onChange={(e) => t(setDescription)(e.target.value)} /></Field>
            </div>
          </details>
        </fieldset>
        <FormActions onCancel={onClose} busy={busy} submitLabel={initial ? "Save changes" : "Add warehouse"} sticky />
      </form>
    </Drawer>
  );
}

type Line = { key: string; productId: string; name: string; quantity: string; tracksExpiry?: boolean; batches: BatchDraft[] };
const newLine = (): Line => ({ key: crypto.randomUUID(), productId: "", name: "", quantity: "1", batches: [newBatch()] });

/** Books goods that arrived at a warehouse without a purchase order. Goods bought on a purchase order are received from Purchases. */
export function ReceiveStockDrawer({ warehouse, onClose }: { warehouse: Warehouse; onClose: () => void }) {
  const receive = useReceiveStock();
  const [lines, setLines] = useState<Line[]>(() => [newLine()]);
  const batchOn = useBatchExpiryOn();
  const [failure, setFailure] = useState<unknown>(null);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  // Messages are numbered by the lines sent, so any change clears them.
  const clear = () => { setProblems({}); setFailure(null); setError(null); };
  const change = (key: string, patch: Partial<Line>) => { clear(); setLines((all) => all.map((l) => (l.key === key ? { ...l, ...patch } : l))); };
  const filled = lines.filter((l) => l.productId);
  const needsBatch = (l: Line) => batchOn && !!l.tracksExpiry;
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    clear();
    if (!filled.length) return setError("Choose at least one product.");
    if (filled.some((l) => !(Number(l.quantity) > 0))) return setError("Every quantity must be above zero.");
    const missing = Object.assign({}, ...filled.map((l, i) => needsBatch(l) ? batchProblems(l.batches, l.quantity, `lines.${i}.batches`) : {})) as Record<string, string>;
    setProblems(missing);
    if (Object.keys(missing).length) return setError("Complete the batch number and expiry date of each medicine.");
    try { await receive.mutateAsync({ id: warehouse.id, data: { lines: filled.map((l) => ({ product_id: l.productId, quantity: Number(l.quantity), ...(needsBatch(l) ? { batches: toBatchInput(l.batches, l.quantity) } : {}) })), reference: reference.trim() || null, note: note.trim() || null } }); onClose(); }
    catch (cause) { setError(fail(cause)); setFailure(cause); }
  }
  return (
    <Drawer open onClose={() => !receive.isPending && onClose()} side="center" size="xl" title={`Receive stock · ${warehouse.name}`} description="Goods that arrived here without a purchase order.">
      <form onSubmit={submit} className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={error} />
        <fieldset disabled={receive.isPending} className="space-y-3">
          <FieldErrors errors={{ ...(failure ? fieldErrorsOf(failure) : {}), ...problems }}>
            {lines.map((l, i) => {
              const prefix = `lines.${filled.indexOf(l)}.batches`;
              return (
                <div key={l.key} className="space-y-3">
                  <ReceiveLine line={l} index={i} onChange={(p) => change(l.key, p)} onRemove={lines.length > 1 ? () => { clear(); setLines((all) => all.filter((x) => x.key !== l.key)); } : undefined} />
                  {l.productId && needsBatch(l) && (
                    <div className="rounded-lg border border-border bg-surface/40 p-3">
                      <BatchLines name={l.name} rows={l.batches} received={l.quantity} prefix={prefix} problem={problems[prefix]} onChange={(batches) => change(l.key, { batches })} />
                    </div>
                  )}
                </div>);
            })}
          </FieldErrors>
          {filled.some(needsBatch) && <p className="text-xs text-muted">{MONTH_ONLY_HINT}</p>}
          <Button type="button" variant="outline" size="sm" onClick={() => setLines((all) => [...all, newLine()])}><Plus size={14} aria-hidden /> Add product</Button>
          <FormSection title="Details" variant="plain">
            <Field label="Reference" hint="Delivery note or document number."><Input maxLength={50} value={reference} onChange={(e) => setReference(e.target.value)} /></Field>
            <Field label="Note"><Input maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          </FormSection>
        </fieldset>
        <FormActions onCancel={onClose} busy={receive.isPending} submitLabel="Receive stock" busyLabel="Receiving…" sticky />
      </form>
    </Drawer>
  );
}

function ReceiveLine({ line, index, onChange, onRemove }: { line: Line; index: number; onChange: (p: Partial<Line>) => void; onRemove?: () => void }) {
  const [search, setSearch] = useState("");
  const products = useProducts(1, 25, useDebouncedValue(search), true);
  return (
    <div className="grid grid-cols-[1fr_6rem_2rem] items-start gap-2">
      <SearchSelect label={`Product ${index + 1}`} value={line.productId} selectedLabel={line.name} query={search} onQueryChange={setSearch} loading={products.isFetching} error={products.isError ? products.error : undefined} onRetry={() => void products.refetch()}
        items={(products.data?.items ?? []).filter((p) => !p.has_variants).map((p) => ({ id: p.id, label: p.name, hint: p.sku ?? undefined }))}
        onSelect={(id) => { const p = products.data?.items.find((x) => x.id === id); onChange({ productId: id, name: p?.name ?? "", tracksExpiry: p?.tracks_expiry, batches: [newBatch()] }); }} placeholder="Search products…" emptyText="No products without variants match" />
      <Input aria-label={`Quantity ${index + 1}`} inputMode="decimal" className="text-right tabular-nums" value={line.quantity} onChange={(e) => onChange({ quantity: e.target.value })} />
      {onRemove ? <Button type="button" size="sm" variant="ghost" aria-label={`Remove product ${index + 1}`} onClick={onRemove}><Trash2 size={14} /></Button> : <span />}
    </div>
  );
}
