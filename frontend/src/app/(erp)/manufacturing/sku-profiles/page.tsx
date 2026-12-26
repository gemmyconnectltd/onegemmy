"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import { TableScroll } from "@/components/ui/TableScroll";
import { useAppConfig } from "@/lib/appConfig";
import { useState } from "react";
import { Boxes, Plus, Trash2, Edit2, Package, AlertCircle } from "lucide-react";
import {
  useSkuProfiles, useProducts, useBoms,
  useCreateSkuProfile, useUpdateSkuProfile, useDeleteSkuProfile,
} from "@/lib/api/hooks";
import type { ApiSkuProfile, MfgFieldGroup } from "@/lib/api/manufacturing";
import { useMfgTerms } from "@/lib/manufacturing/terms";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea, FormFooter } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { TableState } from "@/components/ui/TableState";

const CONTAINER_MODELS = [
  { value: "non_returnable", label: "Non-returnable" },
  { value: "returnable", label: "Returnable" },
  { value: "company_owned", label: "Company-owned" },
  { value: "franchise_owned", label: "Franchise-owned" },
  { value: "customer_owned", label: "Customer-owned (refill or sold outright)" },
] as const;

// Containers the business lends out. A customer-owned container is the customer's, so it is not owed back.
const RETURN_MODELS = new Set(["returnable", "company_owned", "franchise_owned"]);

type FormState = {
  product_id: string;
  nominal_volume_ml: string;
  packaging_type: string;
  container_model: string;
  is_returnable: boolean;
  container_asset_type: string;
  batch_tracking: boolean;
  expiry_policy_days: string;
  quality_spec_ref: string;
  default_bom_id: string;
  refill_product_id: string;
  make_mode: string;
  notes: string;
  is_active: boolean;
};

const EMPTY_FORM: FormState = {
  product_id: "",
  nominal_volume_ml: "",
  packaging_type: "",
  container_model: "non_returnable",
  is_returnable: false,
  container_asset_type: "",
  batch_tracking: true,
  expiry_policy_days: "",
  quality_spec_ref: "",
  default_bom_id: "",
  refill_product_id: "",
  make_mode: "ahead",
  notes: "",
  is_active: true,
};

const label = (value: string) => CONTAINER_MODELS.find((c) => c.value === value)?.label ?? value;

export default function SkuProfilesPage() {
  const { brandColor } = useAppConfig();
  const COLOR = brandColor;
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<ApiSkuProfile | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [moreOptions, setMoreOptions] = useState(false);
  const T = useMfgTerms();

  const profilesQ = useSkuProfiles(1, 500);
  const productsQ = useProducts(1, 500);
  const bomsQ = useBoms(1, 500);
  const loading = profilesQ.isLoading || productsQ.isLoading;
  const listFailed = profilesQ.isError && !profilesQ.data;
  const profiles = profilesQ.data?.items ?? [];
  const products = productsQ.data?.items ?? [];
  const boms = bomsQ.data?.items ?? [];
  // Products that have their own refill can't be a refill themselves.
  const refillOf = new Set(profiles.filter((p) => p.refill_product_id).map((p) => p.product_id));
  const refillTargets = new Set(profiles.map((p) => p.refill_product_id).filter((id): id is string => !!id));
  const approvedFor = new Set(boms.filter((b) => b.status === "Approved").map((b) => b.product_id));
  const atSale = form.make_mode === "at_sale";
  const needsRecipeHere = atSale && !!form.product_id && !approvedFor.has(form.product_id);

  const createProfile = useCreateSkuProfile();
  const updateProfile = useUpdateSkuProfile();
  const deleteProfile = useDeleteSkuProfile();
  const saving = createProfile.isPending || updateProfile.isPending;
  const { confirm, dialog: confirmDialog } = useConfirmDialog();

  const openAdd = () => {
    setEditing(null);
    setForm({ ...EMPTY_FORM });
    setFormError(null);
    setMoreOptions(false);
    setShowForm(true);
  };

  const openEdit = (profile: ApiSkuProfile) => {
    setEditing(profile);
    setForm({
      product_id: profile.product_id,
      nominal_volume_ml: profile.nominal_volume_ml != null ? String(profile.nominal_volume_ml) : "",
      packaging_type: profile.packaging_type ?? "",
      container_model: profile.container_model,
      is_returnable: profile.is_returnable,
      container_asset_type: profile.container_asset_type ?? "",
      batch_tracking: profile.batch_tracking,
      expiry_policy_days: profile.expiry_policy_days != null ? String(profile.expiry_policy_days) : "",
      quality_spec_ref: profile.quality_spec_ref ?? "",
      default_bom_id: profile.default_bom_id ?? "",
      refill_product_id: profile.refill_product_id ?? "",
      make_mode: profile.make_mode ?? "ahead",
      notes: profile.notes ?? "",
      is_active: profile.is_active,
    });
    setFormError(null);
    setMoreOptions(false);
    setShowForm(true);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!form.product_id) {
      setFormError(`Choose the ${T.lower("finished_product")} these details describe.`);
      return;
    }
    const payload = {
      product_id: form.product_id,
      nominal_volume_ml: form.nominal_volume_ml ? Number(form.nominal_volume_ml) : null,
      packaging_type: form.packaging_type.trim() || null,
      container_model: form.container_model,
      is_returnable: form.is_returnable,
      container_asset_type: form.container_asset_type.trim() || null,
      batch_tracking: form.batch_tracking,
      expiry_policy_days: form.expiry_policy_days ? Number(form.expiry_policy_days) : null,
      quality_spec_ref: form.quality_spec_ref.trim() || null,
      default_bom_id: form.default_bom_id || null,
      refill_product_id: form.refill_product_id || null,
      make_mode: form.make_mode,
      notes: form.notes.trim() || null,
      is_active: form.is_active,
    };
    const done = { onSuccess: () => { setError(null); setShowForm(false); }, onError: (err: Error) => setFormError(apiErrorMessage(err, `Failed to save ${T.lower("sku_profile")}`)) };
    if (editing) updateProfile.mutate({ id: editing.id, data: payload }, done);
    else createProfile.mutate(payload, done);
  };

  const handleDelete = (profile: ApiSkuProfile) => {
    confirm({
      title: `Delete ${T.lower("sku_profile")}`,
      message: `Delete the ${T.lower("sku_profile")} of "${profile.product_name ?? `this ${T.lower("finished_product")}`}"? This cannot be undone.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => deleteProfile.mutateAsync(profile.id, {
        onError: (err: Error) => setError(apiErrorMessage(err, `Failed to delete ${T.lower("sku_profile")}`)),
      }),
    });
  };

  const eligibleBoms = boms.filter((b) => !b.product_id || b.product_id === form.product_id);

  const filled: Record<MfgFieldGroup, boolean> = {  // a field that already has a value is always shown
    volume: form.nominal_volume_ml !== "",
    container: form.container_model !== "non_returnable" || form.is_returnable || form.container_asset_type.trim() !== "" || !!form.refill_product_id,
    expiry: form.expiry_policy_days !== "",
    batch_tracking: !form.batch_tracking,
    packaging: form.packaging_type.trim() !== "",
    water_source: false,
  };
  const shows = (g: MfgFieldGroup) => T.field(g) === "show" || filled[g] || moreOptions;
  const anyHidden = (["volume", "container", "expiry", "batch_tracking", "packaging"] as MfgFieldGroup[]).some((g) => !(T.field(g) === "show" || filled[g]));
  const column = (g: MfgFieldGroup, has: (p: ApiSkuProfile) => boolean) => T.field(g) === "show" || profiles.some(has);
  const showVolume = column("volume", (p) => p.nominal_volume_ml != null);
  const showContainer = column("container", (p) => p.container_model !== "non_returnable" || p.is_returnable || !!p.container_asset_type);

  return (
    <div className="space-y-6">
      {confirmDialog}
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">{T.word("sku_profile", true)}</h1>
          <p className="text-sm text-muted mt-0.5">
            {loading ? "Loading..." : `${profiles.length} ${T.lower("finished_product", profiles.length !== 1)}`}
          </p>
        </div>
        <Button color={COLOR} onClick={openAdd}><Plus size={15} /> New {T.lower("sku_profile")}</Button>
      </div>

      {error && (
        <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
          <AlertCircle size={15} /> {error}
          <button className="ml-auto text-xs underline" onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {loading || listFailed ? (
          <TableState loading={loading} error={listFailed ? profilesQ.error : undefined} onRetry={() => void profilesQ.refetch()} />
        ) : profiles.length === 0 ? (
          <div className="py-20 text-center">
            <Boxes size={32} className="text-border mx-auto mb-3" />
            <p className="text-sm font-semibold text-muted">No {T.lower("sku_profile", true)} yet</p>
            <p className="text-xs text-muted mt-1 mb-4">Describe the packaging and quality rules of {T.a("finished_product")} you make</p>
            <Button color={COLOR} size="sm" onClick={openAdd}><Plus size={13} /> New {T.lower("sku_profile")}</Button>
          </div>
        ) : (
          <TableScroll><table className="w-full min-w-[640px]">
            <thead>
              <tr className="border-b border-border text-left">
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{T.word("finished_product")}</th>
                {showVolume && <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Volume</th>}
                {showContainer && <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Container</th>}
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Batch / Expiry</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Status</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {profiles.map((p) => (
                <tr key={p.id} className="hover:bg-surface/50 transition-colors">
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <Package size={13} className="text-muted" />
                      <div>
                        <p className="text-sm font-bold text-foreground">{p.product_name ?? "—"}</p>
                        {p.sku && <p className="text-[11px] text-muted">{p.sku}</p>}
                        {p.make_mode === "at_sale" && <span className="pesaa-badge pesaa-badge-neutral mt-1">Made when sold</span>}
                        {p.needs_recipe && <span className="pesaa-badge pesaa-badge-warning mt-1" title={`Linked as a refill, but it has no approved ${T.lower("bom")}: approve one, then set it to Made when sold.`}>Needs a {T.lower("bom")}</span>}
                      </div>
                    </div>
                  </td>
                  {showVolume && <td className="px-4 py-3 text-sm text-foreground">{p.nominal_volume_ml != null ? `${p.nominal_volume_ml} ml` : "—"}</td>}
                  {showContainer && <td className="px-4 py-3">
                    <p className="text-sm text-foreground">{label(p.container_model)}</p>
                    <p className="text-[11px] text-muted">{p.is_returnable ? "Returnable" : "Single use"}</p>
                  </td>}
                  <td className="px-4 py-3 text-sm text-muted">
                    {p.make_mode === "at_sale" ? "Uses materials at sale" : p.batch_tracking ? "Batch tracked" : "No batch tracking"}
                    {p.expiry_policy_days != null ? ` · ${p.expiry_policy_days}d shelf life` : ""}
                  </td>
                  <td className="px-4 py-3">
                    <span className={`inline-flex items-center px-2 py-0.5 rounded-full border text-[11px] font-semibold ${p.is_active ? "bg-emerald-500/10 text-emerald-600 border-emerald-500/20" : "bg-surface text-muted border-border"}`}>
                      {p.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5 justify-end">
                      <button onClick={() => openEdit(p)}
                        className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-accent hover:bg-accent/10 transition-colors text-[12px] font-semibold">
                        <Edit2 size={13} /> Edit
                      </button>
                      <button onClick={() => handleDelete(p)}
                        className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 transition-colors text-[12px] font-semibold">
                        <Trash2 size={13} /> Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
        </div>
      </div>

      <Drawer open={showForm} onClose={() => setShowForm(false)} side="center" size="wide"
        title={editing ? `Edit ${T.lower("sku_profile")}` : `New ${T.lower("sku_profile")}`}
        description={`Packaging and quality rules for ${T.a("finished_product")} you make`}
       >
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <Field label={T.word("finished_product")} required>
            <Select value={form.product_id} disabled={!!editing}
              onChange={(e) => {
                const id = e.target.value;
                // A product linked as another one's refill is made when sold by default; everything else is made ahead.
                setForm((f) => ({ ...f, product_id: id, default_bom_id: "", make_mode: refillTargets.has(id) ? "at_sale" : "ahead",
                                  batch_tracking: refillTargets.has(id) ? false : f.batch_tracking }));
              }}>
              <option value="">Select {T.lower("finished_product")}...</option>
              {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
          <Field label="How is it made?" hint={atSale ? "No stock of its own: each sale uses its approved recipe's materials (for example a refill, made when the customer brings the container)."
            : "Made on production orders, released by quality, then sold from stock."}>
            <Select value={form.make_mode} onChange={(e) => setForm((f) => ({ ...f, make_mode: e.target.value, batch_tracking: e.target.value === "at_sale" ? false : f.batch_tracking }))}>
              <option value="ahead">Made ahead (production orders)</option>
              <option value="at_sale">Made when sold (uses materials at sale)</option>
            </Select>
          </Field>
          {needsRecipeHere && <p role="alert" className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
            This {T.lower("finished_product")} has no approved {T.lower("bom")} yet. Approve one first: selling it uses that {T.lower("bom")}&apos;s materials.</p>}
          {(shows("volume") || shows("packaging")) && <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {shows("volume") && <Field label="Volume (ml)">
              <Input type="number" min={0} value={form.nominal_volume_ml}
                onChange={(e) => setForm((f) => ({ ...f, nominal_volume_ml: e.target.value }))} placeholder="e.g. 500" />
            </Field>}
            {shows("packaging") && <Field label="Packaging type">
              <Input value={form.packaging_type}
                onChange={(e) => setForm((f) => ({ ...f, packaging_type: e.target.value }))} placeholder="e.g. Box, sachet, jar" />
            </Field>}
          </div>}
          {shows("container") && <>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Container type">
                <Select value={form.container_model}
                  onChange={(e) => {
                    const container_model = e.target.value;
                    setForm((f) => ({ ...f, container_model, is_returnable: RETURN_MODELS.has(container_model) }));
                  }}>
                  {CONTAINER_MODELS.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                </Select>
              </Field>
              <Field label="Container asset type">
                <Input value={form.container_asset_type}
                  onChange={(e) => setForm((f) => ({ ...f, container_asset_type: e.target.value }))} placeholder="e.g. Crate, drum" />
              </Field>
            </div>
            <label className="flex items-center gap-2 text-sm text-foreground">
              <input type="checkbox" checked={form.is_returnable}
                onChange={(e) => setForm((f) => ({ ...f, is_returnable: e.target.checked }))} className="w-4 h-4 rounded" />
              Container is returnable
            </label>
            <Field label="Also sold as a refill" hint="The product sold when the customer brings their own container. The till then asks: refill, or new container?">
              <Select value={form.refill_product_id} onChange={(e) => setForm((f) => ({ ...f, refill_product_id: e.target.value }))}>
                <option value="">Not sold as a refill</option>
                {products.filter((p) => p.id !== form.product_id && !refillOf.has(p.id)).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </Field>
          </>}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {shows("expiry") && <Field label="Expiry (days)">
              <Input type="number" min={0} value={form.expiry_policy_days}
                onChange={(e) => setForm((f) => ({ ...f, expiry_policy_days: e.target.value }))} placeholder="optional" />
            </Field>}
            <Field label="Quality spec reference">
              <Input value={form.quality_spec_ref}
                onChange={(e) => setForm((f) => ({ ...f, quality_spec_ref: e.target.value }))} placeholder="optional" />
            </Field>
          </div>
          <Field label={`Default ${T.lower("bom")}`}>
            <Select value={form.default_bom_id}
              onChange={(e) => setForm((f) => ({ ...f, default_bom_id: e.target.value }))}>
              <option value="">No default {T.lower("bom")}</option>
              {eligibleBoms.map((b) => <option key={b.id} value={b.id}>{b.name} v{b.version} ({b.status})</option>)}
            </Select>
          </Field>
          {shows("batch_tracking") && !atSale && <label className="flex items-center gap-2 text-sm text-foreground">
            <input type="checkbox" checked={form.batch_tracking}
              onChange={(e) => setForm((f) => ({ ...f, batch_tracking: e.target.checked }))} className="w-4 h-4 rounded" />
            Track production in batches
          </label>}
          <label className="flex items-center gap-2 text-sm text-foreground">
            <input type="checkbox" checked={form.is_active}
              onChange={(e) => setForm((f) => ({ ...f, is_active: e.target.checked }))} className="w-4 h-4 rounded" />
            Active
          </label>
          <Field label="Notes">
            <Textarea rows={2} value={form.notes}
              onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))} placeholder="Optional notes..." />
          </Field>
          {anyHidden && (
            <button type="button" onClick={() => setMoreOptions((v) => !v)} aria-expanded={moreOptions}
              className="text-sm font-semibold text-accent hover:underline">
              {moreOptions ? "Fewer options" : "More options"}
            </button>
          )}

          {formError && (
            <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formError}</p>
          )}

          <FormFooter
            submitLabel={editing ? "Save Changes" : `Create ${T.lower("sku_profile")}`} busy={saving} busyLabel="Saving…"
            onCancel={() => setShowForm(false)}
            disabled={saving || !form.product_id}
            color={COLOR}
          />
        </form>
      </Drawer>
    </div>
  );
}
