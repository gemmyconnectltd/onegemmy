"use client";
import { TableScroll } from "@/components/ui/TableScroll";
import { useAppConfig } from "@/lib/appConfig";
import { useState } from "react";
import { Boxes, Plus, Trash2, Edit2, Package, AlertCircle } from "lucide-react";
import {
  useSkuProfiles, useProducts, useBoms,
  useCreateSkuProfile, useUpdateSkuProfile, useDeleteSkuProfile,
} from "@/lib/api/hooks";
import type { ApiSkuProfile } from "@/lib/api/manufacturing";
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
  { value: "customer_owned", label: "Customer-owned" },
] as const;

const RETURN_MODELS = new Set(["returnable", "company_owned", "franchise_owned", "customer_owned"]);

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

  const profilesQ = useSkuProfiles(1, 500);
  const productsQ = useProducts(1, 500);
  const bomsQ = useBoms(1, 500);
  const loading = profilesQ.isLoading || productsQ.isLoading;
  const listFailed = profilesQ.isError && !profilesQ.data;
  const profiles = profilesQ.data?.items ?? [];
  const products = productsQ.data?.items ?? [];
  const boms = bomsQ.data?.items ?? [];

  const createProfile = useCreateSkuProfile();
  const updateProfile = useUpdateSkuProfile();
  const deleteProfile = useDeleteSkuProfile();
  const saving = createProfile.isPending || updateProfile.isPending;
  const { confirm, dialog: confirmDialog } = useConfirmDialog();

  const openAdd = () => {
    setEditing(null);
    setForm({ ...EMPTY_FORM });
    setFormError(null);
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
      notes: profile.notes ?? "",
      is_active: profile.is_active,
    });
    setFormError(null);
    setShowForm(true);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!form.product_id) {
      setFormError("Choose the finished product this profile describes.");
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
      notes: form.notes.trim() || null,
      is_active: form.is_active,
    };
    const done = { onSuccess: () => { setError(null); setShowForm(false); }, onError: (err: Error) => setFormError((err as { detail?: string })?.detail ?? "Failed to save SKU profile") };
    if (editing) updateProfile.mutate({ id: editing.id, data: payload }, done);
    else createProfile.mutate(payload, done);
  };

  const handleDelete = (profile: ApiSkuProfile) => {
    confirm({
      title: "Delete SKU profile",
      message: `Delete the profile for "${profile.product_name ?? "this product"}"? This cannot be undone.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => deleteProfile.mutateAsync(profile.id, {
        onError: (err: Error) => setError((err as { detail?: string })?.detail ?? "Failed to delete SKU profile"),
      }),
    });
  };

  const eligibleBoms = boms.filter((b) => !b.product_id || b.product_id === form.product_id);

  return (
    <div className="space-y-6">
      {confirmDialog}
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">SKU Profiles</h1>
          <p className="text-sm text-muted mt-0.5">
            {loading ? "Loading..." : `${profiles.length} bottled product${profiles.length === 1 ? "" : "s"}`}
          </p>
        </div>
        <Button color={COLOR} onClick={openAdd}><Plus size={15} /> New Profile</Button>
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
            <p className="text-sm font-semibold text-muted">No SKU profiles yet</p>
            <p className="text-xs text-muted mt-1 mb-4">Describe the bottle, packaging and quality rules for a finished product</p>
            <Button color={COLOR} size="sm" onClick={openAdd}><Plus size={13} /> New Profile</Button>
          </div>
        ) : (
          <TableScroll><table className="w-full min-w-[760px]">
            <thead>
              <tr className="border-b border-border text-left">
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Product</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Volume</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Container</th>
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
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-sm text-foreground">{p.nominal_volume_ml != null ? `${p.nominal_volume_ml} ml` : "—"}</td>
                  <td className="px-4 py-3">
                    <p className="text-sm text-foreground">{label(p.container_model)}</p>
                    <p className="text-[11px] text-muted">{p.is_returnable ? "Returnable" : "Single use"}</p>
                  </td>
                  <td className="px-4 py-3 text-sm text-muted">
                    {p.batch_tracking ? "Batch tracked" : "No batch tracking"}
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
        title={editing ? "Edit SKU Profile" : "New SKU Profile"}
        description="Packaging and quality rules for a finished bottled product"
       >
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <Field label="Finished product" required>
            <Select value={form.product_id} disabled={!!editing}
              onChange={(e) => setForm((f) => ({ ...f, product_id: e.target.value, default_bom_id: "" }))}>
              <option value="">Select product...</option>
              {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Nominal volume (ml)">
              <Input type="number" min={0} value={form.nominal_volume_ml}
                onChange={(e) => setForm((f) => ({ ...f, nominal_volume_ml: e.target.value }))} placeholder="e.g. 500" />
            </Field>
            <Field label="Packaging type">
              <Input value={form.packaging_type}
                onChange={(e) => setForm((f) => ({ ...f, packaging_type: e.target.value }))} placeholder="e.g. PET bottle" />
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Container model">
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
                onChange={(e) => setForm((f) => ({ ...f, container_asset_type: e.target.value }))} placeholder="e.g. 500ml crate" />
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm text-foreground">
            <input type="checkbox" checked={form.is_returnable}
              onChange={(e) => setForm((f) => ({ ...f, is_returnable: e.target.checked }))} className="w-4 h-4 rounded" />
            Container is returnable
          </label>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Expiry policy (days)">
              <Input type="number" min={0} value={form.expiry_policy_days}
                onChange={(e) => setForm((f) => ({ ...f, expiry_policy_days: e.target.value }))} placeholder="optional" />
            </Field>
            <Field label="Quality spec reference">
              <Input value={form.quality_spec_ref}
                onChange={(e) => setForm((f) => ({ ...f, quality_spec_ref: e.target.value }))} placeholder="optional" />
            </Field>
          </div>
          <Field label="Default BOM">
            <Select value={form.default_bom_id}
              onChange={(e) => setForm((f) => ({ ...f, default_bom_id: e.target.value }))}>
              <option value="">No default BOM</option>
              {eligibleBoms.map((b) => <option key={b.id} value={b.id}>{b.name} v{b.version} ({b.status})</option>)}
            </Select>
          </Field>
          <label className="flex items-center gap-2 text-sm text-foreground">
            <input type="checkbox" checked={form.batch_tracking}
              onChange={(e) => setForm((f) => ({ ...f, batch_tracking: e.target.checked }))} className="w-4 h-4 rounded" />
            Track production in batches
          </label>
          <label className="flex items-center gap-2 text-sm text-foreground">
            <input type="checkbox" checked={form.is_active}
              onChange={(e) => setForm((f) => ({ ...f, is_active: e.target.checked }))} className="w-4 h-4 rounded" />
            Active
          </label>
          <Field label="Notes">
            <Textarea rows={2} value={form.notes}
              onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))} placeholder="Optional notes..." />
          </Field>

          {formError && (
            <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formError}</p>
          )}

          <FormFooter
            submitLabel={editing ? "Save Changes" : "Create Profile"} busy={saving} busyLabel="Saving…"
            onCancel={() => setShowForm(false)}
            disabled={saving || !form.product_id}
            color={COLOR}
          />
        </form>
      </Drawer>
    </div>
  );
}
