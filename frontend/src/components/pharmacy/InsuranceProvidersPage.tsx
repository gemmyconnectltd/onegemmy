"use client";

import { useState } from "react";
import { Building2, Pencil, Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Textarea } from "@/components/ui/Form";
import { FormErrorSummary } from "@/components/ui/FormKit";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useCreatePharmacyInsuranceProvider, usePharmacyInsuranceProviders, useUpdatePharmacyInsuranceProvider, } from "@/lib/api/hooks";
import type { ApiInsuranceProvider } from "@/lib/api";
import { useCan } from "@/lib/can";
import { useSubmit } from "@/lib/useSubmit";
import { DrawerFooter, InsuranceToolbar, activeParam, type ActiveFilter, PageError, StatusBadge } from "./InsuranceShared";

type ProviderForm = { name: string; code: string; contact_name: string; phone: string; email: string; notes: string; is_active: boolean };
const emptyForm: ProviderForm = { name: "", code: "", contact_name: "", phone: "", email: "", notes: "", is_active: true };

function fromProvider(provider: ApiInsuranceProvider): ProviderForm {
  return { name: provider.name, code: provider.code, contact_name: provider.contact_name ?? "", phone: provider.phone ?? "", email: provider.email ?? "", notes: provider.notes ?? "", is_active: provider.is_active };
}

export function InsuranceProvidersPage() {
  const can = useCan();
  const canAdd = can("pharmacy", "create");
  const canEdit = can("pharmacy", "update");
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [active, setActive] = useState<ActiveFilter>("all");
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<ApiInsuranceProvider | null>(null);
  const [form, setForm] = useState<ProviderForm>(emptyForm);
  const query = usePharmacyInsuranceProviders(page, search, activeParam(active));
  const create = useCreatePharmacyInsuranceProvider();
  const update = useUpdatePharmacyInsuranceProvider();
  const submit = useSubmit(
    async () => {
      const body = { ...form, contact_name: form.contact_name.trim() || null, phone: form.phone.trim() || null, email: form.email.trim() || null, notes: form.notes.trim() || null };
      return editing ? update.mutateAsync({ id: editing.id, data: body }) : create.mutateAsync(body);
    },
    { success: editing ? "Provider updated" : "Provider added", onSuccess: () => { setOpen(false); setEditing(null); setForm(emptyForm); } },
  );
  const openNew = () => { submit.reset(); setEditing(null); setForm(emptyForm); setOpen(true); };
  const openEdit = (provider: ApiInsuranceProvider) => { submit.reset(); setEditing(provider); setForm(fromProvider(provider)); setOpen(true); };
  const setField = <K extends keyof ProviderForm>(key: K, value: ProviderForm[K]) => setForm((current) => ({ ...current, [key]: value }));

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3"><div><h1 className="pesaa-page-title">Insurance providers</h1><p className="mt-0.5 text-sm text-muted">Manage the insurance companies your pharmacy accepts.</p></div>{canAdd && <Button onClick={openNew}><Plus size={15} aria-hidden />Add provider</Button>}</header>
      <InsuranceToolbar search={search} onSearch={(value) => { setSearch(value); setPage(1); }} active={active} onActiveChange={(value) => { setActive(value); setPage(1); }} action={<span className="hidden items-center gap-2 text-xs text-muted sm:flex"><Building2 size={15} aria-hidden />{query.data?.total ?? 0} providers</span>} placeholder="Search provider name or code" />
      {query.isError && !query.data && <PageError error={query.error} fallback="Insurance providers could not be loaded." />}
      {!query.isError && (query.data?.items.length || query.isLoading) ? <section className="overflow-hidden rounded-xl border border-border bg-card"><TableScroll label="Insurance providers"><table className="w-full min-w-[820px] text-left text-sm"><thead className="border-b border-border bg-surface text-xs font-semibold text-muted"><tr><th className="px-4 py-3">Provider</th><th className="px-4 py-3">Contact</th><th className="px-4 py-3">Plans</th><th className="px-4 py-3">Status</th>{canEdit && <th className="px-4 py-3 text-right">Action</th>}</tr></thead><tbody className="divide-y divide-border">{query.data?.items.map((provider) => <tr key={provider.id} className="hover:bg-surface"><td className="px-4 py-3"><p className="font-medium text-foreground">{provider.name}</p><p className="font-mono text-xs text-muted">{provider.code}</p></td><td className="px-4 py-3 text-muted">{provider.contact_name || provider.email || provider.phone || "—"}</td><td className="px-4 py-3 tabular-nums">{provider.plan_count}</td><td className="px-4 py-3"><StatusBadge active={provider.is_active} /></td>{canEdit && <td className="px-4 py-3 text-right"><Button size="sm" variant="outline" onClick={() => openEdit(provider)}><Pencil size={14} aria-hidden />Edit</Button></td>}</tr>)}</tbody></table></TableScroll>{query.data && <Pagination page={query.data.page} pageSize={query.data.page_size} total={query.data.total} onPageChange={setPage} itemLabel="providers" />}</section> : <TableState loading={query.isLoading} error={query.isError ? query.error : undefined} onRetry={() => void query.refetch()} empty title="No insurance providers yet" hint="Add the first provider to start configuring pharmacy coverage." action={canAdd ? <Button size="sm" onClick={openNew}>Add provider</Button> : undefined} filtered={!!search || active !== "all"} onClearFilters={() => { setSearch(""); setActive("all"); setPage(1); }} />}
      <Drawer open={open} onClose={() => setOpen(false)} title={editing ? "Edit insurance provider" : "Add insurance provider"} description="Provider codes identify the insurer across plans and future claims." size="lg" footer={<DrawerFooter formId="insurance-provider-form" onCancel={() => setOpen(false)} busy={submit.busy} submitLabel={editing ? "Save provider" : "Add provider"} />}>
        <form id="insurance-provider-form" className="space-y-4 p-5" onSubmit={(event) => { event.preventDefault(); void submit.submit(); }}>
          <FormErrorSummary error={submit.error} />
          <FieldErrors errors={submit.fieldErrors}>
            <div className="grid gap-4 sm:grid-cols-2"><Field label="Provider name" name="name" required><Input name="name" value={form.name} onChange={(event) => setField("name", event.target.value)} required /></Field><Field label="Provider code" name="code" required hint="Short code used in plan and claim references"><Input name="code" value={form.code} onChange={(event) => setField("code", event.target.value)} required /></Field><Field label="Contact person" name="contact_name"><Input name="contact_name" value={form.contact_name} onChange={(event) => setField("contact_name", event.target.value)} /></Field><Field label="Phone" name="phone"><Input name="phone" value={form.phone} onChange={(event) => setField("phone", event.target.value)} /></Field><Field label="Email" name="email"><Input type="email" name="email" value={form.email} onChange={(event) => setField("email", event.target.value)} /></Field><Field label="Status" name="is_active"><label className="flex h-10 items-center gap-2 rounded-lg border border-border px-3 text-sm"><Input type="checkbox" name="is_active" className="h-4 w-4" checked={form.is_active} onChange={(event) => setField("is_active", event.target.checked)} />Accept new coverage from this provider</label></Field><Field label="Notes" name="notes" className="sm:col-span-2"><Textarea name="notes" rows={4} value={form.notes} onChange={(event) => setField("notes", event.target.value)} placeholder="Internal setup notes" /></Field></div>
          </FieldErrors>
        </form>
      </Drawer>
    </div>
  );
}
