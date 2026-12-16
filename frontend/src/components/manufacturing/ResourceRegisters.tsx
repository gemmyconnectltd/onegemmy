"use client";
import { TableScroll } from "@/components/ui/TableScroll";
import { useAppConfig } from "@/lib/appConfig";
import { useState } from "react";
import {
  Droplets, Plus, Trash2, Edit2, AlertCircle, CheckCircle, XCircle, Gauge, ClipboardList, Waves,
} from "lucide-react";
import {
  useSupplySources, useCreateSupplySource, useUpdateSupplySource, useDeleteSupplySource,
  useMeters, useCreateMeter, useUpdateMeter, useDeleteMeter,
  useMeterReadings, useCreateMeterReading, useReviewMeterReading,
  useMaterialIntakes, useCreateMaterialIntake,
  useUsageEntries, useCreateUsageEntry, useUsageSummary,
} from "@/lib/api/hooks";
import type {
  ApiSupplySource, ApiMeter, ApiMeterReading, ApiMaterialIntake, ApiUsageEntry,
} from "@/lib/api/manufacturing";
import { BASE_UNIT, RESOURCES, RESOURCE_UNITS } from "@/lib/api/manufacturing";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea, FormFooter } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { TableState } from "@/components/ui/TableState";
import { useMfgTerms } from "@/lib/manufacturing/terms";

const SOURCE_TYPES: [string, string][] = [["utility", "Utility (grid, mains)"], ["own_source", "Own source (well, generator…)"], ["supplier", "Supplier"], ["delivery", "Delivery (tanker, truck)"], ["other", "Other"]];
const BALANCE_CATEGORIES = ["production", "cleaning", "staff_use", "process_reject", "measured_loss", "closing_stock"];
const resLabel = (r: string) => r.replace(/_/g, " ").replace(/\b\w/g, (m) => m.toUpperCase());

const fmtDT = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");
const catLabel = (c: string) => c.replace(/_/g, " ").replace(/\b\w/g, (m) => m.toUpperCase());
const toIso = (local: string) => (local ? new Date(local).toISOString() : "");
const nowLocal = () => {
  const d = new Date();
  d.setSeconds(0, 0);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};
const monthStart = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`;
};
const today = () => new Date().toISOString().slice(0, 10);

function StatusPill({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-full border text-[11px] font-semibold ${ok ? "bg-emerald-500/10 text-emerald-600 border-emerald-500/20" : "bg-surface text-muted border-border"}`}>
      {children}
    </span>
  );
}

const SECTIONS = {
  sources: { title: "Sources", text: "Where production resources come from: utilities, your own sources, suppliers and deliveries." },
  meters: { title: "Meters", text: "Meters on each source: water, electricity, gas, fuel or raw materials." },
  readings: { title: "Meter readings", text: "Cumulative readings, reviewed before they count as use." },
  intake: { title: "Material intake", text: "Resources and raw materials received into storage for production." },
  usage: { title: "Usage", text: "Where each resource went: production, cleaning, losses and what is left." },
} as const;

/** One manufacturing register (each has its own tab in Manufacturing). */
export function ResourceRegister({ section }: { section: keyof typeof SECTIONS }) {
  const meta = SECTIONS[section];
  return (
    <div className="min-w-0 space-y-4 md:space-y-5">
      <header className="pesaa-responsive-toolbar">
        <h1 className="pesaa-page-title text-foreground">{meta.title}</h1>
        <p className="mt-0.5 text-sm text-muted">{meta.text}</p>
      </header>
      {section === "sources" && <SourcesTab />}
      {section === "meters" && <MetersTab />}
      {section === "readings" && <ReadingsTab />}
      {section === "intake" && <IntakeTab />}
      {section === "usage" && <BalanceTab />}
    </div>
  );
}

/* ── Sources ─────────────────────────────────────────────────────────────── */

type SourceForm = {
  name: string; resource: string; requires_permit: boolean; source_type: string; source_ref: string; supplier_owner: string;
  permit_reference: string; approved_use: string; is_verified: boolean; status: string; notes: string;
};
const EMPTY_SOURCE: SourceForm = {
  name: "", resource: "water", requires_permit: false, source_type: "utility", source_ref: "", supplier_owner: "", permit_reference: "",
  approved_use: "", is_verified: false, status: "inactive", notes: "",
};

function SourcesTab() {
  const T = useMfgTerms();
  const waterFirst = T.field("water_source") === "show";
  const { brandColor } = useAppConfig();
  const COLOR = brandColor;
  const q = useSupplySources(1, 500);
  const create = useCreateSupplySource();
  const update = useUpdateSupplySource();
  const del = useDeleteSupplySource();
  const { confirm, dialog } = useConfirmDialog();
  const [show, setShow] = useState(false);
  const [editing, setEditing] = useState<ApiSupplySource | null>(null);
  const [form, setForm] = useState<SourceForm>(EMPTY_SOURCE);
  const [err, setErr] = useState<string | null>(null);
  const [formErr, setFormErr] = useState<string | null>(null);
  const saving = create.isPending || update.isPending;

  const rows = q.data?.items ?? [];
  const openAdd = () => { setEditing(null); setForm({ ...EMPTY_SOURCE, resource: waterFirst ? "water" : "electricity" }); setFormErr(null); setShow(true); };
  const openEdit = (s: ApiSupplySource) => {
    setEditing(s);
    setForm({
      name: s.name, resource: s.resource, requires_permit: s.requires_permit, source_type: s.source_type, source_ref: s.source_ref ?? "",
      supplier_owner: s.supplier_owner ?? "", permit_reference: s.permit_reference ?? "",
      approved_use: s.approved_use ?? "", is_verified: s.is_verified, status: s.status, notes: s.notes ?? "",
    });
    setFormErr(null); setShow(true);
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault(); setFormErr(null);
    if (!form.name.trim()) return setFormErr("Give this source a name.");
    const payload = {
      name: form.name.trim(), resource: form.resource, requires_permit: form.requires_permit, source_type: form.source_type, source_ref: form.source_ref.trim() || null,
      supplier_owner: form.supplier_owner.trim() || null, permit_reference: form.permit_reference.trim() || null,
      approved_use: form.approved_use.trim() || null, is_verified: form.is_verified, status: form.status,
      notes: form.notes.trim() || null,
    };
    const done = { onSuccess: () => { setErr(null); setShow(false); }, onError: (x: Error) => setFormErr((x as { detail?: string })?.detail ?? "Failed to save source") };
    if (editing) update.mutate({ id: editing.id, data: payload }, done);
    else create.mutate(payload, done);
  };
  const remove = (s: ApiSupplySource) => confirm({
    title: "Delete source", message: `Delete "${s.name}"?`, confirmLabel: "Delete", danger: true,
    onConfirm: () => del.mutateAsync(s.id, { onError: (x: Error) => setErr((x as { detail?: string })?.detail ?? "Failed to delete") }),
  });

  return (
    <div className="space-y-4">
      {dialog}
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <p className="text-sm text-muted">{q.isLoading ? "Loading..." : `${rows.length} source${rows.length === 1 ? "" : "s"}`}</p>
        <Button color={COLOR} size="sm" onClick={openAdd}><Plus size={14} /> New Source</Button>
      </div>
      {err && <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3"><AlertCircle size={15} /> {err}<button className="ml-auto text-xs underline" onClick={() => setErr(null)}>Dismiss</button></div>}
      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {q.isLoading || (q.isError && !q.data) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : rows.length === 0 ? (
          <div className="py-16 text-center"><Waves size={30} className="text-border mx-auto mb-3" /><p className="text-sm font-semibold text-muted">No sources yet</p></div>
        ) : (
          <TableScroll><table className="w-full min-w-[720px]">
            <thead><tr className="border-b border-border text-left">
              {["Name", "Type", "Permit", "Verified", "Status", ""].map((h) => (
                <th key={h} className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{h}</th>
              ))}
            </tr></thead>
            <tbody className="divide-y divide-border">
              {rows.map((s) => (
                <tr key={s.id} className="hover:bg-surface/50">
                  <td className="px-4 py-3 text-sm font-bold text-foreground">{s.name}</td>
                  <td className="px-4 py-3 text-sm text-muted">{s.source_type}</td>
                  <td className="px-4 py-3 text-sm text-muted">{s.permit_reference ?? "—"}</td>
                  <td className="px-4 py-3"><StatusPill ok={s.is_verified}>{s.is_verified ? "Verified" : "Unverified"}</StatusPill></td>
                  <td className="px-4 py-3"><StatusPill ok={s.status === "active"}>{s.status}</StatusPill></td>
                  <td className="px-4 py-3"><div className="flex justify-end gap-1.5">
                    <button onClick={() => openEdit(s)} className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-accent hover:bg-accent/10 text-[12px] font-semibold"><Edit2 size={13} /> Edit</button>
                    <button onClick={() => remove(s)} className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 text-[12px] font-semibold"><Trash2 size={13} /> Delete</button>
                  </div></td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div></div>
      <Drawer open={show} onClose={() => setShow(false)} title={editing ? "Edit Source" : "New Source"} side="center" size="wide">
        <form onSubmit={submit} className="space-y-4 p-4 sm:p-6">
          <Field label="Name" required><Input value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} placeholder={waterFirst ? "e.g. Mains water, borehole" : "e.g. Grid power, main supplier"} /></Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Resource" required><Select value={form.resource} disabled={!!editing} onChange={(e) => setForm((f) => ({ ...f, resource: e.target.value }))}>{RESOURCES.map((r) => <option key={r} value={r}>{resLabel(r)}</option>)}</Select></Field>
            <Field label="Source type"><Select value={form.source_type} onChange={(e) => setForm((f) => ({ ...f, source_type: e.target.value }))}>{SOURCE_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
            <Field label="Source reference"><Input value={form.source_ref} onChange={(e) => setForm((f) => ({ ...f, source_ref: e.target.value }))} placeholder="Account / meter no." /></Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Supplier / owner"><Input value={form.supplier_owner} onChange={(e) => setForm((f) => ({ ...f, supplier_owner: e.target.value }))} /></Field>
            <Field label="Permit reference" hint={form.requires_permit ? "Required before this source can be switched active" : "Optional"}><Input value={form.permit_reference} onChange={(e) => setForm((f) => ({ ...f, permit_reference: e.target.value }))} /></Field>
          </div>
          <Field label="Approved use"><Input value={form.approved_use} onChange={(e) => setForm((f) => ({ ...f, approved_use: e.target.value }))} placeholder="e.g. production, cleaning" /></Field>
          <label className="flex items-center gap-2 text-sm text-foreground"><input type="checkbox" checked={form.requires_permit} onChange={(e) => setForm((f) => ({ ...f, requires_permit: e.target.checked }))} className="h-4 w-4 rounded" /> Needs a permit or authorisation before use</label>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Status"><Select value={form.status} onChange={(e) => setForm((f) => ({ ...f, status: e.target.value }))}><option value="inactive">Inactive</option><option value="active">Active</option><option value="suspended">Suspended</option></Select></Field>
            <label className="flex items-center gap-2 text-sm text-foreground mt-6"><input type="checkbox" checked={form.is_verified} onChange={(e) => setForm((f) => ({ ...f, is_verified: e.target.checked }))} className="w-4 h-4 rounded" /> Verified & authorised</label>
          </div>
          <Field label="Notes"><Textarea rows={2} value={form.notes} onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))} /></Field>
          {formErr && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formErr}</p>}
          <FormFooter submitLabel={editing ? "Save Changes" : "Create Source"} busy={saving} busyLabel="Saving…" onCancel={() => setShow(false)} disabled={saving || !form.name.trim()} color={COLOR} />
        </form>
      </Drawer>
    </div>
  );
}

/* ── Meters ──────────────────────────────────────────────────────────────── */

type MeterForm = {
  source_id: string; meter_ref: string; serial_number: string; unit: string;
  opening_reading: string; calibration_date: string; calibration_due_date: string; status: string; notes: string;
};
const EMPTY_METER: MeterForm = {
  source_id: "", meter_ref: "", serial_number: "", unit: "m3", opening_reading: "0",
  calibration_date: "", calibration_due_date: "", status: "inactive", notes: "",
};

function MetersTab() {
  const { brandColor } = useAppConfig();
  const COLOR = brandColor;
  const q = useMeters(1, 500);
  const sourcesQ = useSupplySources(1, 500);
  const create = useCreateMeter();
  const update = useUpdateMeter();
  const del = useDeleteMeter();
  const { confirm, dialog } = useConfirmDialog();
  const [show, setShow] = useState(false);
  const [editing, setEditing] = useState<ApiMeter | null>(null);
  const [form, setForm] = useState<MeterForm>(EMPTY_METER);
  const [err, setErr] = useState<string | null>(null);
  const [formErr, setFormErr] = useState<string | null>(null);
  const saving = create.isPending || update.isPending;

  const rows = q.data?.items ?? [];
  const sources = sourcesQ.data?.items ?? [];
  const openAdd = () => { setEditing(null); setForm({ ...EMPTY_METER, source_id: sources[0]?.id ?? "" }); setFormErr(null); setShow(true); };
  const openEdit = (m: ApiMeter) => {
    setEditing(m);
    setForm({
      source_id: m.source_id, meter_ref: m.meter_ref, serial_number: m.serial_number ?? "",
      unit: m.unit, opening_reading: String(m.opening_reading), calibration_date: m.calibration_date ?? "",
      calibration_due_date: m.calibration_due_date ?? "", status: m.status, notes: m.notes ?? "",
    });
    setFormErr(null); setShow(true);
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault(); setFormErr(null);
    if (!form.source_id) return setFormErr("Choose the source this meter is on.");
    if (!form.meter_ref.trim()) return setFormErr("Give this meter a reference.");
    const payload = {
      source_id: form.source_id, meter_ref: form.meter_ref.trim(),
      serial_number: form.serial_number.trim() || null, unit: form.unit,
      opening_reading: Number(form.opening_reading) || 0,
      calibration_date: form.calibration_date || null, calibration_due_date: form.calibration_due_date || null,
      status: form.status, notes: form.notes.trim() || null,
    };
    const done = { onSuccess: () => { setErr(null); setShow(false); }, onError: (x: Error) => setFormErr((x as { detail?: string })?.detail ?? "Failed to save meter") };
    if (editing) update.mutate({ id: editing.id, data: { ...payload, source_id: undefined } }, done);
    else create.mutate(payload, done);
  };
  const remove = (m: ApiMeter) => confirm({
    title: "Delete meter", message: `Delete meter "${m.meter_ref}"?`, confirmLabel: "Delete", danger: true,
    onConfirm: () => del.mutateAsync(m.id, { onError: (x: Error) => setErr((x as { detail?: string })?.detail ?? "Failed to delete") }),
  });

  return (
    <div className="space-y-4">
      {dialog}
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <p className="text-sm text-muted">{q.isLoading ? "Loading..." : `${rows.length} meter${rows.length === 1 ? "" : "s"}`}</p>
        <Button color={COLOR} size="sm" onClick={openAdd}><Plus size={14} /> New Meter</Button>
      </div>
      {err && <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3"><AlertCircle size={15} /> {err}<button className="ml-auto text-xs underline" onClick={() => setErr(null)}>Dismiss</button></div>}
      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {q.isLoading || (q.isError && !q.data) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : rows.length === 0 ? (
          <div className="py-16 text-center"><Gauge size={30} className="text-border mx-auto mb-3" /><p className="text-sm font-semibold text-muted">No meters yet</p></div>
        ) : (
          <TableScroll><table className="w-full min-w-[720px]">
            <thead><tr className="border-b border-border text-left">
              {["Meter", "Source", "Unit", "Opening", "Calibration due", "Status", ""].map((h) => (
                <th key={h} className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{h}</th>
              ))}
            </tr></thead>
            <tbody className="divide-y divide-border">
              {rows.map((m) => (
                <tr key={m.id} className="hover:bg-surface/50">
                  <td className="px-4 py-3"><p className="text-sm font-bold text-foreground">{m.meter_ref}</p>{m.serial_number && <p className="text-[11px] text-muted">{m.serial_number}</p>}</td>
                  <td className="px-4 py-3 text-sm text-muted">{m.supply_source_name ?? "—"}</td>
                  <td className="px-4 py-3 text-sm text-muted">{m.unit}</td>
                  <td className="px-4 py-3 text-sm text-muted">{m.opening_reading}</td>
                  <td className="px-4 py-3 text-sm text-muted">
                    {m.calibration_due_date ?? "—"}
                    {m.calibration_warning && <span className={`block text-[11px] font-semibold ${(m.calibration_days_left ?? 0) < 0 ? "text-red-600" : "text-amber-700"}`}>{m.calibration_warning}</span>}
                  </td>
                  <td className="px-4 py-3"><StatusPill ok={m.status === "active"}>{m.status}</StatusPill></td>
                  <td className="px-4 py-3"><div className="flex justify-end gap-1.5">
                    <button onClick={() => openEdit(m)} className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-accent hover:bg-accent/10 text-[12px] font-semibold"><Edit2 size={13} /> Edit</button>
                    <button onClick={() => remove(m)} className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 text-[12px] font-semibold"><Trash2 size={13} /> Delete</button>
                  </div></td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div></div>
      <Drawer open={show} onClose={() => setShow(false)} title={editing ? "Edit Meter" : "New Meter"} side="center" size="wide">
        <form onSubmit={submit} className="space-y-4 p-4 sm:p-6">
          <Field label="Source" required><Select value={form.source_id} disabled={!!editing} onChange={(e) => setForm((f) => ({ ...f, source_id: e.target.value }))}><option value="">Select source...</option>{sources.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.status})</option>)}</Select></Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Meter reference" required><Input value={form.meter_ref} onChange={(e) => setForm((f) => ({ ...f, meter_ref: e.target.value }))} placeholder="e.g. M-01" /></Field>
            <Field label="Serial number"><Input value={form.serial_number} onChange={(e) => setForm((f) => ({ ...f, serial_number: e.target.value }))} /></Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Unit"><Select value={form.unit} onChange={(e) => setForm((f) => ({ ...f, unit: e.target.value }))}>{(RESOURCE_UNITS[sources.find((x) => x.id === form.source_id)?.resource ?? "water"] ?? ["L"]).map((u) => <option key={u} value={u}>{u === "m3" ? "m³" : u}</option>)}</Select></Field>
            <Field label="Opening reading"><Input type="number" min={0} value={form.opening_reading} onChange={(e) => setForm((f) => ({ ...f, opening_reading: e.target.value }))} /></Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Calibration / verification date" required={form.status === "active"}><Input type="date" value={form.calibration_date} onChange={(e) => setForm((f) => ({ ...f, calibration_date: e.target.value }))} /></Field>
            <Field label="Calibration due"><Input type="date" value={form.calibration_due_date} onChange={(e) => setForm((f) => ({ ...f, calibration_due_date: e.target.value }))} /></Field>
          </div>
          <Field label="Status"><Select value={form.status} onChange={(e) => setForm((f) => ({ ...f, status: e.target.value }))}><option value="inactive">Inactive</option><option value="active">Active</option><option value="replaced">Replaced</option></Select></Field>
          <Field label="Notes"><Textarea rows={2} value={form.notes} onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))} /></Field>
          {formErr && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formErr}</p>}
          <FormFooter submitLabel={editing ? "Save Changes" : "Create Meter"} busy={saving} busyLabel="Saving…" onCancel={() => setShow(false)} disabled={saving || !form.meter_ref.trim() || !form.source_id} color={COLOR} />
        </form>
      </Drawer>
    </div>
  );
}

/* ── Readings ────────────────────────────────────────────────────────────── */

type ReadingForm = {
  meter_id: string; reading_at: string; reading_type: string; current_reading: string;
  previous_reading: string; evidence_url: string; correction_reason: string; notes: string;
};
const EMPTY_READING: ReadingForm = {
  meter_id: "", reading_at: "", reading_type: "normal", current_reading: "",
  previous_reading: "", evidence_url: "", correction_reason: "", notes: "",
};

function ReadingsTab() {
  const { brandColor } = useAppConfig();
  const COLOR = brandColor;
  const q = useMeterReadings(1, 500);
  const metersQ = useMeters(1, 500);
  const create = useCreateMeterReading();
  const review = useReviewMeterReading();
  const [show, setShow] = useState(false);
  const [form, setForm] = useState<ReadingForm>(EMPTY_READING);
  const [err, setErr] = useState<string | null>(null);
  const [formErr, setFormErr] = useState<string | null>(null);

  const rows = q.data?.items ?? [];
  const meters = (metersQ.data?.items ?? []).filter((m) => m.status === "active");
  const openAdd = () => { setForm({ ...EMPTY_READING, meter_id: meters[0]?.id ?? "", reading_at: nowLocal() }); setFormErr(null); setShow(true); };
  const submit = (e: React.FormEvent) => {
    e.preventDefault(); setFormErr(null);
    if (!form.meter_id) return setFormErr("Choose the meter.");
    if (!form.reading_at) return setFormErr("Set when the reading was taken.");
    const payload = {
      reading_at: toIso(form.reading_at), reading_type: form.reading_type,
      current_reading: Number(form.current_reading) || 0,
      previous_reading: form.previous_reading ? Number(form.previous_reading) : null,
      evidence_url: form.evidence_url.trim() || null,
      correction_reason: form.correction_reason.trim() || null, notes: form.notes.trim() || null,
    };
    create.mutate({ meterId: form.meter_id, data: payload }, {
      onSuccess: () => { setErr(null); setShow(false); },
      onError: (x: Error) => setFormErr((x as { detail?: string })?.detail ?? "Failed to record reading"),
    });
  };
  const decide = (r: ApiMeterReading, status: "approved" | "rejected") =>
    review.mutate({ id: r.id, data: { status } }, { onError: (x: Error) => setErr((x as { detail?: string })?.detail ?? "Failed to review reading") });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <p className="text-sm text-muted">{q.isLoading ? "Loading..." : `${rows.length} reading${rows.length === 1 ? "" : "s"}`}</p>
        <Button color={COLOR} size="sm" onClick={openAdd}><Plus size={14} /> Record Reading</Button>
      </div>
      {err && <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3"><AlertCircle size={15} /> {err}<button className="ml-auto text-xs underline" onClick={() => setErr(null)}>Dismiss</button></div>}
      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {q.isLoading || (q.isError && !q.data) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : rows.length === 0 ? (
          <div className="py-16 text-center"><Droplets size={30} className="text-border mx-auto mb-3" /><p className="text-sm font-semibold text-muted">No readings yet</p></div>
        ) : (
          <TableScroll><table className="w-full min-w-[820px]">
            <thead><tr className="border-b border-border text-left">
              {["Taken", "Type", "Previous", "Current", "Consumption", "Status", ""].map((h) => (
                <th key={h} className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{h}</th>
              ))}
            </tr></thead>
            <tbody className="divide-y divide-border">
              {rows.map((r) => (
                <tr key={r.id} className="hover:bg-surface/50">
                  <td className="px-4 py-3 text-sm text-foreground">{fmtDT(r.reading_at)}</td>
                  <td className="px-4 py-3 text-sm text-muted">{r.reading_type}</td>
                  <td className="px-4 py-3 text-sm text-muted">{r.previous_reading} {r.unit}</td>
                  <td className="px-4 py-3 text-sm text-muted">{r.current_reading} {r.unit}</td>
                  <td className="px-4 py-3 text-sm text-foreground">
                    {Number(r.consumption).toLocaleString()} {r.unit === "m3" ? "m³" : r.unit}
                    {r.unit === "m3" && <span className="block text-[11px] text-muted">{Number(r.consumption_base).toLocaleString()} L</span>}
                  </td>
                  <td className="px-4 py-3"><StatusPill ok={r.status === "approved"}>{r.status}</StatusPill></td>
                  <td className="px-4 py-3"><div className="flex justify-end gap-1.5">
                    {r.status === "pending" && <>
                      <button onClick={() => decide(r, "approved")} className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-emerald-500/10 text-emerald-600 hover:bg-emerald-500/20 text-[12px] font-semibold"><CheckCircle size={13} /> Approve</button>
                      <button onClick={() => decide(r, "rejected")} className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 text-[12px] font-semibold"><XCircle size={13} /> Reject</button>
                    </>}
                  </div></td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div></div>
      <Drawer open={show} onClose={() => setShow(false)} title="Record Meter Reading" side="center" size="wide">
        <form onSubmit={submit} className="space-y-4 p-4 sm:p-6">
          <Field label="Meter" required><Select value={form.meter_id} onChange={(e) => setForm((f) => ({ ...f, meter_id: e.target.value }))}><option value="">Select meter...</option>{meters.map((m) => <option key={m.id} value={m.id}>{m.meter_ref} — {m.supply_source_name ?? "source"}</option>)}</Select></Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Taken at" required><Input type="datetime-local" value={form.reading_at} onChange={(e) => setForm((f) => ({ ...f, reading_at: e.target.value }))} /></Field>
            <Field label="Reading type"><Select value={form.reading_type} onChange={(e) => setForm((f) => ({ ...f, reading_type: e.target.value }))}><option value="normal">Normal</option><option value="correction">Correction</option><option value="rollover">Rollover</option><option value="replacement">Replacement</option></Select></Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Current reading" required hint="Cumulative meter value"><Input type="number" min={0} step="any" value={form.current_reading} onChange={(e) => setForm((f) => ({ ...f, current_reading: e.target.value }))} /></Field>
            <Field label="Previous reading" hint="Leave blank to use the last reading"><Input type="number" min={0} step="any" value={form.previous_reading} onChange={(e) => setForm((f) => ({ ...f, previous_reading: e.target.value }))} /></Field>
          </div>
          {(form.reading_type === "correction" || form.reading_type === "rollover" || form.reading_type === "replacement") && (
            <Field label="Correction reason" required><Input value={form.correction_reason} onChange={(e) => setForm((f) => ({ ...f, correction_reason: e.target.value }))} placeholder="Why is this reading corrected?" /></Field>
          )}
          <Field label="Evidence URL"><Input value={form.evidence_url} onChange={(e) => setForm((f) => ({ ...f, evidence_url: e.target.value }))} placeholder="Photo of the meter (optional)" /></Field>
          <Field label="Notes"><Textarea rows={2} value={form.notes} onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))} /></Field>
          {formErr && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formErr}</p>}
          <FormFooter submitLabel="Record Reading" busy={create.isPending} busyLabel="Saving…" onCancel={() => setShow(false)} disabled={create.isPending || !form.meter_id || !form.reading_at || !form.current_reading} color={COLOR} />
        </form>
      </Drawer>
    </div>
  );
}

/* ── Intake ──────────────────────────────────────────────────────────────── */

type IntakeForm = {
  source_id: string; meter_id: string; intake_at: string; quantity: string;
  unit: string; storage_ref: string; storage_capacity: string; notes: string;
};
const EMPTY_INTAKE: IntakeForm = {
  source_id: "", meter_id: "", intake_at: "", quantity: "", unit: "L",
  storage_ref: "", storage_capacity: "", notes: "",
};

function IntakeTab() {
  const { brandColor } = useAppConfig();
  const COLOR = brandColor;
  const q = useMaterialIntakes(1, 500);
  const sourcesQ = useSupplySources(1, 500);
  const metersQ = useMeters(1, 500);
  const create = useCreateMaterialIntake();
  const [show, setShow] = useState(false);
  const [form, setForm] = useState<IntakeForm>(EMPTY_INTAKE);
  const [err, setErr] = useState<string | null>(null);
  const [formErr, setFormErr] = useState<string | null>(null);

  const rows = q.data?.items ?? [];
  const sources = sourcesQ.data?.items ?? [];
  const meters = metersQ.data?.items ?? [];
  const openAdd = () => { setForm({ ...EMPTY_INTAKE, source_id: sources[0]?.id ?? "", intake_at: nowLocal() }); setFormErr(null); setShow(true); };
  const submit = (e: React.FormEvent) => {
    e.preventDefault(); setFormErr(null);
    if (!form.source_id) return setFormErr("Choose the source.");
    if (!form.intake_at) return setFormErr("Set when the intake happened.");
    const payload = {
      source_id: form.source_id, meter_id: form.meter_id || null,
      intake_at: toIso(form.intake_at), quantity: Number(form.quantity) || 0, unit: form.unit,
      storage_ref: form.storage_ref.trim() || null,
      storage_capacity: form.storage_capacity ? Number(form.storage_capacity) : null,
      notes: form.notes.trim() || null,
    };
    create.mutate(payload, {
      onSuccess: () => { setErr(null); setShow(false); },
      onError: (x: Error) => setFormErr((x as { detail?: string })?.detail ?? "Failed to record intake"),
    });
  };
  const sourceMeters = meters.filter((m) => m.source_id === form.source_id);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <p className="text-sm text-muted">{q.isLoading ? "Loading..." : `${rows.length} intake record${rows.length === 1 ? "" : "s"}`}</p>
        <Button color={COLOR} size="sm" onClick={openAdd}><Plus size={14} /> Record Intake</Button>
      </div>
      {err && <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3"><AlertCircle size={15} /> {err}<button className="ml-auto text-xs underline" onClick={() => setErr(null)}>Dismiss</button></div>}
      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {q.isLoading || (q.isError && !q.data) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : rows.length === 0 ? (
          <div className="py-16 text-center"><ClipboardList size={30} className="text-border mx-auto mb-3" /><p className="text-sm font-semibold text-muted">No intake recorded yet</p></div>
        ) : (
          <TableScroll><table className="w-full min-w-[720px]">
            <thead><tr className="border-b border-border text-left">
              {["Date", "Source", "Volume", "Tank", "Recorded"].map((h) => (
                <th key={h} className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{h}</th>
              ))}
            </tr></thead>
            <tbody className="divide-y divide-border">
              {rows.map((r: ApiMaterialIntake) => (
                <tr key={r.id} className="hover:bg-surface/50">
                  <td className="px-4 py-3 text-sm text-foreground">{fmtDT(r.intake_at)}</td>
                  <td className="px-4 py-3 text-sm text-muted">{r.supply_source_name ?? "—"}</td>
                  <td className="px-4 py-3 text-sm text-foreground">{Number(r.quantity).toLocaleString()} {r.unit}</td>
                  <td className="px-4 py-3 text-sm text-muted">{r.storage_ref ?? "—"}{r.storage_capacity ? ` (capacity ${r.storage_capacity})` : ""}</td>
                  <td className="px-4 py-3 text-sm text-muted">{fmtDT(r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div></div>
      <Drawer open={show} onClose={() => setShow(false)} title="Record Intake" side="center" size="wide">
        <form onSubmit={submit} className="space-y-4 p-4 sm:p-6">
          <Field label="Source" required><Select value={form.source_id} onChange={(e) => setForm((f) => ({ ...f, source_id: e.target.value, meter_id: "" }))}><option value="">Select source...</option>{sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></Field>
          <Field label="Meter"><Select value={form.meter_id} onChange={(e) => setForm((f) => ({ ...f, meter_id: e.target.value }))}><option value="">No meter link</option>{sourceMeters.map((m) => <option key={m.id} value={m.id}>{m.meter_ref}</option>)}</Select></Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Intake at" required><Input type="datetime-local" value={form.intake_at} onChange={(e) => setForm((f) => ({ ...f, intake_at: e.target.value }))} /></Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Quantity" required><Input type="number" min={0} step="any" value={form.quantity} onChange={(e) => setForm((f) => ({ ...f, quantity: e.target.value }))} /></Field>
              <Field label="Unit"><Select value={form.unit} onChange={(e) => setForm((f) => ({ ...f, unit: e.target.value }))}>{(RESOURCE_UNITS[sources.find((x) => x.id === form.source_id)?.resource ?? "water"] ?? ["L"]).map((u) => <option key={u} value={u}>{u === "m3" ? "m³" : u}</option>)}</Select></Field>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Storage"><Input value={form.storage_ref} onChange={(e) => setForm((f) => ({ ...f, storage_ref: e.target.value }))} placeholder="e.g. Tank A, Store 2" /></Field>
            <Field label="Storage capacity"><Input type="number" min={0} value={form.storage_capacity} onChange={(e) => setForm((f) => ({ ...f, storage_capacity: e.target.value }))} /></Field>
          </div>
          <Field label="Notes"><Textarea rows={2} value={form.notes} onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))} /></Field>
          {formErr && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formErr}</p>}
          <FormFooter submitLabel="Record Intake" busy={create.isPending} busyLabel="Saving…" onCancel={() => setShow(false)} disabled={create.isPending || !form.source_id || !form.intake_at || !form.quantity} color={COLOR} />
        </form>
      </Drawer>
    </div>
  );
}

/* ── Balance ─────────────────────────────────────────────────────────────── */

type BalanceForm = { period_date: string; category: string; quantity_base: string; source_id: string; notes: string };
const EMPTY_BALANCE: BalanceForm = { period_date: "", category: "production", quantity_base: "", source_id: "", notes: "" };

function BalanceTab() {
  const T = useMfgTerms();
  const { brandColor } = useAppConfig();
  const COLOR = brandColor;
  const [start, setStart] = useState(monthStart());
  const [end, setEnd] = useState(today());
  const [resource, setResource] = useState(T.field("water_source") === "show" ? "water" : "electricity");
  const unit = BASE_UNIT[resource] ?? "unit";
  const [show, setShow] = useState(false);
  const [form, setForm] = useState<BalanceForm>(EMPTY_BALANCE);
  const [err, setErr] = useState<string | null>(null);
  const [formErr, setFormErr] = useState<string | null>(null);

  const q = useUsageEntries(1, 500, undefined, start, end);
  const summaryQ = useUsageSummary(start, end, resource);
  const sourcesQ = useSupplySources(1, 500);
  const create = useCreateUsageEntry();

  const rows = q.data?.items ?? [];
  const sources = sourcesQ.data?.items ?? [];
  const summary = summaryQ.data;
  const openAdd = () => { setForm({ ...EMPTY_BALANCE, period_date: today() }); setFormErr(null); setShow(true); };
  const submit = (e: React.FormEvent) => {
    e.preventDefault(); setFormErr(null);
    if (!form.period_date) return setFormErr("Set the period date.");
    if (!form.quantity_base) return setFormErr(`Enter the quantity in ${unit}.`);
    const payload = {
      period_date: form.period_date, category: form.category, resource,
      quantity_base: Number(form.quantity_base) || 0,
      source_id: form.source_id || null, notes: form.notes.trim() || null,
    };
    create.mutate(payload, {
      onSuccess: () => { setErr(null); setShow(false); },
      onError: (x: Error) => setFormErr((x as { detail?: string })?.detail ?? "Failed to record allocation"),
    });
  };

  const stat = (labelText: string, value: number) => (
    <div className="bg-card border border-border rounded-xl p-4">
      <p className="text-[11px] font-semibold text-muted uppercase tracking-wide">{labelText}</p>
      <p className="text-xl font-bold text-foreground mt-1">{Math.round(value).toLocaleString()} <span className="text-sm font-medium text-muted">{unit}</span></p>
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="flex items-end gap-3 flex-wrap">
        <Field label="From"><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="To"><Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        <Field label="Resource"><Select value={resource} onChange={(e) => setResource(e.target.value)}>{RESOURCES.map((r) => <option key={r} value={r}>{resLabel(r)}</option>)}</Select></Field>
        <div className="ml-auto"><Button color={COLOR} size="sm" onClick={openAdd}><Plus size={14} /> Add Usage</Button></div>
      </div>

      {summaryQ.isError && <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3"><AlertCircle size={15} /> {(summaryQ.error as { detail?: string })?.detail ?? "Failed to compute water balance"}</div>}

      {summary && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {stat("Metered", Number(summary.metered_base))}
            {stat("Intake", Number(summary.intake_base))}
            {stat("Allocated", Number(summary.allocated_base))}
            {stat("Unallocated", Number(summary.unallocated_base))}
          </div>
          {summary.exceptions.length > 0 ? (
            <div className="bg-amber-500/10 border border-amber-500/20 rounded-xl px-4 py-3 space-y-1">
              {summary.exceptions.map((ex, i) => (
                <p key={i} className="text-[13px] text-amber-700 flex items-start gap-2"><AlertCircle size={14} className="mt-0.5 flex-shrink-0" /> {ex}</p>
              ))}
            </div>
          ) : (
            <div className="bg-emerald-500/10 border border-emerald-500/20 rounded-xl px-4 py-3 text-[13px] text-emerald-700 flex items-center gap-2"><CheckCircle size={14} /> Water balance reconciles for this period.</div>
          )}
        </>
      )}

      {err && <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3"><AlertCircle size={15} /> {err}</div>}

      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {q.isLoading || (q.isError && !q.data) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : rows.length === 0 ? (
          <div className="py-16 text-center"><Droplets size={30} className="text-border mx-auto mb-3" /><p className="text-sm font-semibold text-muted">No allocations in this period</p></div>
        ) : (
          <TableScroll><table className="w-full min-w-[640px]">
            <thead><tr className="border-b border-border text-left">
              {["Date", "Category", "Volume", "Notes"].map((h) => (
                <th key={h} className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{h}</th>
              ))}
            </tr></thead>
            <tbody className="divide-y divide-border">
              {rows.map((r: ApiUsageEntry) => (
                <tr key={r.id} className="hover:bg-surface/50">
                  <td className="px-4 py-3 text-sm text-foreground">{r.period_date}</td>
                  <td className="px-4 py-3 text-sm text-muted">{catLabel(r.category)}</td>
                  <td className="px-4 py-3 text-sm text-foreground">{r.quantity_base.toLocaleString()} {BASE_UNIT[r.resource] ?? ""}</td>
                  <td className="px-4 py-3 text-sm text-muted">{r.notes ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div></div>

      <Drawer open={show} onClose={() => setShow(false)} title="Add Usage" side="center" size="wide">
        <form onSubmit={submit} className="space-y-4 p-4 sm:p-6">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Period date" required><Input type="date" value={form.period_date} onChange={(e) => setForm((f) => ({ ...f, period_date: e.target.value }))} /></Field>
            <Field label="Category" required><Select value={form.category} onChange={(e) => setForm((f) => ({ ...f, category: e.target.value }))}>{BALANCE_CATEGORIES.map((c) => <option key={c} value={c}>{catLabel(c)}</option>)}</Select></Field>
          </div>
          <Field label={`Quantity (${unit})`} required><Input type="number" min={0} step="any" value={form.quantity_base} onChange={(e) => setForm((f) => ({ ...f, quantity_base: e.target.value }))} /></Field>
          <Field label="Source"><Select value={form.source_id} onChange={(e) => setForm((f) => ({ ...f, source_id: e.target.value }))}><option value="">Allocated across sources</option>{sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></Field>
          <Field label="Notes"><Textarea rows={2} value={form.notes} onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))} /></Field>
          {formErr && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formErr}</p>}
          <FormFooter submitLabel="Add Usage" busy={create.isPending} busyLabel="Saving…" onCancel={() => setShow(false)} disabled={create.isPending || !form.period_date || !form.quantity_base} color={COLOR} />
        </form>
      </Drawer>
    </div>
  );
}
