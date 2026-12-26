"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { useEffect, useState } from "react";
import { ExternalLink, Package, Store, Truck } from "lucide-react";
import { SettingRow, SettingsCard } from "@/components/settings/parts";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { PageLoader } from "@/components/ui/PageLoader";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";
import { useAuth } from "@/lib/auth";
import { useCurrentTenant } from "@/lib/api/hooks";
import {
  shopUrl, useSaveShopSettings, useSetShopProducts, useShopProducts, useShopSettings,
  type ShopProductFilter, type ShopSettings, type ShopSettingsInput,
} from "@/lib/api/shop";

type Draft = Required<ShopSettingsInput>;
const TEXT = ["description", "banner_title", "banner_text", "contact_phone", "contact_email", "contact_address", "delivery_note", "pickup_note", "policies"] as const;

function draftOf(s: ShopSettings): Draft {
  return {
    is_visible: s.is_visible, description: s.description ?? "", banner_title: s.banner_title ?? "", banner_text: s.banner_text ?? "",
    contact_phone: s.contact_phone ?? "", contact_email: s.contact_email ?? "", contact_address: s.contact_address ?? "",
    delivery_enabled: s.delivery_enabled, delivery_fee: s.delivery_fee, delivery_note: s.delivery_note ?? "",
    pickup_enabled: s.pickup_enabled, pickup_branch_id: s.pickup_branch_id ?? "", pickup_note: s.pickup_note ?? "", policies: s.policies ?? "",
  };
}
const errorText = (e: unknown, fallback: string) => apiErrorMessage(e, fallback);

/** Business Settings → Online shop. Pesaa switches the shop on per business; the business sets it up here. */
export default function OnlineShopSettingsPage() {
  const settings = useShopSettings();
  const { hasPermission } = useAuth();
  const canEdit = hasPermission("tenants:update");
  if (settings.isLoading) return <PageLoader variant="compact" />;
  const s = settings.data;
  if (!s) return <p role="alert" className="text-sm text-red-600 dark:text-red-400">Online shop settings could not be loaded. Refresh the page to try again.</p>;
  if (!s.opened_by_pesaa) {
    return (
      <SettingsCard icon={Store} title="Online shop" description="Sell your products online with Pesaa Shop: customers browse, order and follow their orders on your own shop page.">
        <SettingRow label="Online shop" hint="Pesaa switches the online shop on for your business. Contact Pesaa support to start selling online.">
          <span className="rounded-full border border-border bg-surface px-2.5 py-1 text-[11px] font-semibold text-muted">Off</span>
        </SettingRow>
      </SettingsCard>
    );
  }
  return (
    <div className="space-y-4">
      <SettingsForm key={JSON.stringify(s)} settings={s} canEdit={canEdit} />
      {hasPermission("items:read") && <ShopProducts canEdit={hasPermission("items:update")} />}
    </div>
  );
}

function SettingsForm({ settings: s, canEdit }: { settings: ShopSettings; canEdit: boolean }) {
  const save = useSaveShopSettings();
  const { data: tenant } = useCurrentTenant();
  const [draft, setDraft] = useState<Draft>(() => draftOf(s));
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const url = shopUrl(s.slug);
  const dirty = JSON.stringify(draft) !== JSON.stringify(draftOf(s));
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => { setDraft((d) => ({ ...d, [k]: v })); setMessage(null); };
  const text = (k: (typeof TEXT)[number]) => ({ value: draft[k] as string, disabled: !canEdit, onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => set(k, e.target.value) });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!draft.delivery_enabled && !draft.pickup_enabled) { setMessage({ kind: "error", text: "Offer delivery, pickup or both, so customers can receive their orders." }); return; }
    if (draft.pickup_enabled && !draft.pickup_branch_id) { setMessage({ kind: "error", text: "Choose the branch where customers pick up their orders." }); return; }
    const body: ShopSettingsInput = { ...draft, pickup_branch_id: draft.pickup_branch_id || null, delivery_fee: Number(draft.delivery_fee) || 0 };
    for (const k of TEXT) body[k] = (draft[k] as string).trim();
    try { await save.mutateAsync(body); setMessage({ kind: "ok", text: "Shop settings saved." }); }
    catch (err) { setMessage({ kind: "error", text: errorText(err, "Shop settings could not be saved. Try again.") }); }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <SettingsCard icon={Store} title="Online shop" description="Your Pesaa Shop: customers browse your products, order, and follow their orders. Orders arrive in Sales as Pending; nothing leaves stock until you complete them.">
        <SettingRow label="Shop is open" hint={draft.is_visible ? "Customers can see your shop and order." : "The shop is hidden: customers see that it isn't available."}>
          <Toggle checked={draft.is_visible} onChange={(v) => set("is_visible", v)} disabled={!canEdit} label={draft.is_visible ? "Close the shop" : "Open the shop"} />
        </SettingRow>
        <SettingRow label="Shop address" hint="Share this link with your customers.">
          <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 break-all text-sm font-semibold text-accent hover:underline">{url.replace(/^https?:\/\//, "")} <ExternalLink size={14} /></a>
        </SettingRow>
        <div className="grid gap-4 py-4 sm:grid-cols-2">
          <Field label="Shop description" hint="Shown on your home page and in search results." className="sm:col-span-2"><Textarea rows={3} maxLength={2000} {...text("description")} /></Field>
          <Field label="Banner title" hint={`Empty shows “${tenant?.name ?? "your business name"}”.`}><Input maxLength={120} {...text("banner_title")} /></Field>
          <Field label="Banner text"><Input maxLength={300} {...text("banner_text")} /></Field>
          <Field label="Contact phone" hint={s.defaults.phone ? `Empty uses ${s.defaults.phone}.` : undefined}><Input type="tel" maxLength={50} placeholder={s.defaults.phone ?? ""} {...text("contact_phone")} /></Field>
          <Field label="Contact email" hint={s.defaults.email ? `Empty uses ${s.defaults.email}.` : undefined}><Input type="email" maxLength={255} placeholder={s.defaults.email ?? ""} {...text("contact_email")} /></Field>
          <Field label="Contact address" className="sm:col-span-2" hint={s.defaults.address ? `Empty uses ${s.defaults.address}.` : undefined}><Input maxLength={500} placeholder={s.defaults.address ?? ""} {...text("contact_address")} /></Field>
        </div>
      </SettingsCard>

      <SettingsCard icon={Truck} title="Delivery and pickup" description="How customers receive their orders. Payment is agreed with the customer: the shop takes no payment online.">
        <SettingRow label="Delivery" hint="Customers give an address; you deliver.">
          <Toggle checked={draft.delivery_enabled} onChange={(v) => set("delivery_enabled", v)} disabled={!canEdit} label={draft.delivery_enabled ? "Stop delivery" : "Offer delivery"} />
        </SettingRow>
        {draft.delivery_enabled && (
          <div className="grid gap-4 border-b border-border py-4 sm:grid-cols-2">
            <Field label={`Delivery fee (${tenant?.currency ?? ""})`} hint="Collected on delivery. It is not part of the sale total; 0 means free delivery.">
              <Input type="number" min={0} step="any" inputMode="decimal" value={String(draft.delivery_fee)} disabled={!canEdit} onChange={(e) => set("delivery_fee", e.target.value === "" ? 0 : Number(e.target.value))} />
            </Field>
            <Field label="Delivery note" hint="e.g. Kigali only, within 24 hours."><Input maxLength={300} {...text("delivery_note")} /></Field>
          </div>
        )}
        <SettingRow label="Pickup" hint="Customers collect their order at a branch, free.">
          <Toggle checked={draft.pickup_enabled} onChange={(v) => set("pickup_enabled", v)} disabled={!canEdit} label={draft.pickup_enabled ? "Stop pickup" : "Offer pickup"} />
        </SettingRow>
        {draft.pickup_enabled && (
          <div className="grid gap-4 py-4 sm:grid-cols-2">
            <Field label="Pickup branch" required>
              <Select value={draft.pickup_branch_id ?? ""} disabled={!canEdit} onChange={(e) => set("pickup_branch_id", e.target.value)}>
                <option value="">Choose a branch…</option>
                {s.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </Select>
            </Field>
            <Field label="Pickup note" hint="e.g. Open 8:00–18:00, ask at the counter."><Input maxLength={300} {...text("pickup_note")} /></Field>
          </div>
        )}
        <div className="border-t border-border py-4">
          <Field label="Store policies" hint="Returns, delivery times, how customers pay. Shown on your shop's policies page."><Textarea rows={5} maxLength={5000} {...text("policies")} /></Field>
        </div>
      </SettingsCard>

      <div className="flex flex-wrap items-center gap-3">
        {canEdit
          ? <Button type="submit" disabled={!dirty || save.isPending}>{save.isPending ? "Saving…" : "Save shop settings"}</Button>
          : <p className="text-sm text-muted">Only users who can change business settings can edit the shop.</p>}
        {dirty && canEdit && <Button type="button" variant="ghost" onClick={() => { setDraft(draftOf(s)); setMessage(null); }}>Discard changes</Button>}
        {message && <p role={message.kind === "error" ? "alert" : "status"} className={message.kind === "error" ? "text-sm text-red-600 dark:text-red-400" : "text-sm text-muted"}>{message.text}</p>}
      </div>
    </form>
  );
}

function ShopProducts({ canEdit }: { canEdit: boolean }) {
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [only, setOnly] = useState<ShopProductFilter>("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [error, setError] = useState<string | null>(null);
  const list = useShopProducts(q, only, page, pageSize);
  const change = useSetShopProducts();
  useEffect(() => { const t = setTimeout(() => { setQ(search.trim()); setPage(1); }, 300); return () => clearTimeout(t); }, [search]);

  const update = async (id: string, body: { sell_online?: boolean; featured_online?: boolean }) => {
    setError(null);
    try { await change.mutateAsync({ product_ids: [id], ...body }); }
    catch (e) { setError(errorText(e, "The product could not be changed. Try again.")); }
  };
  const rows = list.data?.items ?? [];

  return (
    <SettingsCard icon={Package} title="Products online" description="Every product for sale shows in the shop unless you hide it here. Featured products lead your home page. Stock and prices come from your main branch.">
      <div className="flex flex-col gap-3 py-4 sm:flex-row">
        <Input type="search" aria-label="Search products" placeholder="Search by name or SKU" value={search} onChange={(e) => setSearch(e.target.value)} className="sm:max-w-xs" />
        <Select aria-label="Show" value={only} onChange={(e) => { setOnly(e.target.value as ShopProductFilter); setPage(1); }} className="sm:max-w-48">
          <option value="">All products</option>
          <option value="online">Shown online</option>
          <option value="hidden">Hidden online</option>
          <option value="featured">Featured</option>
        </Select>
      </div>
      {error && <p role="alert" className="pb-3 text-sm text-red-600 dark:text-red-400">{error}</p>}
      {list.isLoading || list.isError || rows.length === 0 ? (
        <TableState loading={list.isLoading} error={list.isError ? errorText(list.error, "Products could not be loaded.") : undefined} onRetry={() => list.refetch()}
          empty filtered={!!(q || only)} onClearFilters={() => { setSearch(""); setOnly(""); setPage(1); }} title="No products" hint="Products you sell appear here." />
      ) : (
        <TableScroll label="Products online">
          <table className="w-full text-sm">
            <thead><tr className="border-b border-border text-left text-[12px] text-muted">
              <th className="py-2 pr-3 font-semibold">Product</th><th className="py-2 pr-3 font-semibold">Category</th>
              <th className="py-2 pr-3 text-right font-semibold">Price</th><th className="py-2 pr-3 font-semibold">Shown online</th><th className="py-2 font-semibold">Featured</th>
            </tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id} className="border-b border-border last:border-0">
                  <td className="py-2.5 pr-3"><span className="block font-medium text-foreground">{p.name}</span>{p.sku && <span className="font-mono text-[12px] text-muted">{p.sku}</span>}</td>
                  <td className="py-2.5 pr-3 text-muted">{p.category ?? "—"}</td>
                  <td className="py-2.5 pr-3 text-right tabular-nums">{p.price.toLocaleString()}</td>
                  <td className="py-2.5 pr-3"><Toggle checked={p.sell_online} disabled={!canEdit || change.isPending} onChange={(v) => update(p.id, { sell_online: v })} label={`${p.sell_online ? "Hide" : "Show"} ${p.name} online`} /></td>
                  <td className="py-2.5"><Toggle checked={p.featured_online} disabled={!canEdit || change.isPending} onChange={(v) => update(p.id, { featured_online: v })} label={`${p.featured_online ? "Unfeature" : "Feature"} ${p.name}`} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      )}
      {(list.data?.total ?? 0) > 0 && <Pagination page={page} pageSize={pageSize} total={list.data?.total ?? 0} onPageChange={setPage}
        onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="products" className="py-3" />}
    </SettingsCard>
  );
}
