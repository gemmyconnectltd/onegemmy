"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/Button";
import { Building2, ShieldCheck, Store } from "lucide-react";
import { useEffect, useState } from "react";
import { Field, Input, Select } from "@/components/ui/Form";
import { useCurrentTenant, useMyEntitlements, useOnboarding, useUpdateMyTenant } from "@/lib/api/hooks";
import type { Tenant } from "@/lib/api";
import { PageLoader } from "@/components/ui/PageLoader";
import { NotAvailable, SaveBar, SettingsCard } from "@/components/settings/parts";
import { BusinessCode } from "@/components/settings/BusinessCode";

const URL_RE = /^https?:\/\/\S+\.\S+$/i;

/** Owns the form's local state, initialised from `tenant` — only mounts once `tenant` has loaded. */
function BusinessInfoForm({ tenant }: { tenant: Tenant }) {
  const updateTenant = useUpdateMyTenant();
  const initial = { name: tenant.name ?? "", phone: tenant.phone ?? "", email: tenant.email ?? "", tin: tenant.tin ?? "", address: tenant.address ?? "", city: tenant.city ?? "", country: tenant.country ?? "", website: tenant.website ?? "", business_type: tenant.business_type ?? "", preferred_contact: tenant.preferred_contact ?? "email" };
  const [form, setForm] = useState(initial);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof initial, v: string) => { setForm((f) => ({ ...f, [k]: v })); setSaved(false); };

  const dirty = (Object.keys(initial) as (keyof typeof initial)[]).some((k) => form[k].trim() !== initial[k].trim());
  const nameErr = !form.name.trim() ? "Business name is required" : null;
  const emailErr = form.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim()) ? "Enter a valid email, e.g. info@mybusiness.com" : null;
  const webErr = form.website.trim() && !URL_RE.test(form.website.trim()) ? "Use a full address, e.g. https://example.com" : null;

  // Leaving with unsaved edits asks first.
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const save = async (e?: React.SyntheticEvent) => {
    e?.preventDefault();
    if (!dirty || nameErr || webErr) return;
    setError(null);
    try {
      await updateTenant.mutateAsync({ id: tenant.id, data: { name: form.name.trim(), phone: form.phone.trim() || null, email: form.email.trim() || null, tin: form.tin.trim() || null, address: form.address.trim() || null, city: form.city.trim() || null, country: form.country.trim() || null, website: form.website.trim() || null, business_type: form.business_type.trim() || null, preferred_contact: form.preferred_contact === "phone" || form.preferred_contact === "whatsapp" || form.preferred_contact === "all" ? form.preferred_contact : "email" } });
      setSaved(true);
    } catch (err: unknown) {
      setError(apiErrorMessage(err, "Couldn't save your business information. Try again."));
    }
  };

  return (
    <form data-workspace-dirty={dirty} onSubmit={save} noValidate className="min-w-0 space-y-4">
      <div className="grid items-start gap-4 lg:grid-cols-2">
      <SettingsCard title="Business Information" description="Basic details about your business." icon={Building2}>
      <div className="grid gap-4 py-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <p className="mb-1.5 text-[12px] font-semibold text-foreground">Business Identification Code</p>
          <BusinessCode code={tenant.business_code} />
          <p className="mt-1 text-[11px] text-muted">Your permanent PESAA business number. Give it to PESAA support to find your business quickly. It never changes.</p>
        </div>
        <Field label="Business name" required><Input value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="My Shop" aria-invalid={!!nameErr} />{nameErr && <p role="alert" className="mt-1 text-[11px] text-red-600">{nameErr}</p>}</Field>
        <Field label="Phone"><Input type="tel" value={form.phone} onChange={(e) => set("phone", e.target.value)} placeholder="+250 7XX XXX XXX" /></Field>
        <Field label="Business email"><Input type="email" value={form.email} onChange={(e) => set("email", e.target.value)} placeholder="info@mybusiness.com" aria-invalid={!!emailErr} />{emailErr && <p role="alert" className="mt-1 text-[11px] text-red-600">{emailErr}</p>}</Field>
        <Field label="TIN (tax number)"><Input value={form.tin} onChange={(e) => set("tin", e.target.value)} placeholder="e.g. 123456789" /></Field>
        <Field label="Address" className="sm:col-span-2"><Input value={form.address} onChange={(e) => set("address", e.target.value)} placeholder="KG 7 Ave" /></Field>
        <Field label="City"><Input value={form.city} onChange={(e) => set("city", e.target.value)} placeholder="Kigali" /></Field>
        <Field label="Country"><Input value={form.country} onChange={(e) => set("country", e.target.value)} placeholder="Rwanda" /></Field>
        <Field label="Preferred contact" hint="How Pesaa support and account staff should reach you first." className="sm:col-span-2">
          <Select value={form.preferred_contact} onChange={(e) => set("preferred_contact", e.target.value)}><option value="whatsapp">WhatsApp</option><option value="phone">Phone call</option><option value="email">Email</option><option value="all">All</option></Select>
        </Field>
        <Field label="Website" className="sm:col-span-2"><Input value={form.website} onChange={(e) => set("website", e.target.value)} placeholder="https://example.com" aria-invalid={!!webErr} />{webErr && <p role="alert" className="mt-1 text-[11px] text-red-600">{webErr}</p>}</Field>
      </div>
      </SettingsCard>
      <SettingsCard title="Business Type & Operations" description="Configure your business type and operational preferences." icon={Store}>
        <IndustryInfo tenant={tenant} />
        <div className="py-3"><Field label="Business type"><Input value={form.business_type} onChange={(e) => set("business_type", e.target.value)} placeholder="e.g. Retail" /></Field></div>
        <NotAvailable label="Business registration number (TIN)" hint="Registration details cannot be stored yet." />
        <NotAvailable label="Default branch" hint="Manage your locations in Settings → Branches." />
        <NotAvailable label="Allow online orders" hint="Online ordering preferences are not available yet." />
      </SettingsCard>
      </div>
      <div className="overflow-hidden rounded-xl border border-border">
      <SaveBar dirty={dirty} invalid={!!nameErr || !!webErr} saving={updateTenant.isPending} saved={saved} error={error} onSave={() => void save()} onReset={() => { setForm(initial); setError(null); }} />
      </div>
    </form>
  );
}

/** The industry and kind of business, as chosen at sign-up. Read-only: changing them also changes which modules the business
 *  uses, so Pesaa does it (Super Admin › Modules by industry › Move a business). */
function IndustryInfo({ tenant }: { tenant: Tenant }) {
  const options = useOnboarding().data?.options;
  const industry = options?.industries.find((i) => i.value === tenant.industry);
  const kinds = tenant.industry ? options?.business_kinds[tenant.industry] ?? [] : [];
  const kind = kinds.find((k) => k.value === tenant.business_kind);
  const label = (text?: string) => text?.replace(/\s*\(.*\)\s*$/, "");  // "Pharmacy (chemist, drug shop)" → "Pharmacy"
  return (
    <div className="grid gap-4 border-b border-border py-3 sm:grid-cols-2">
      <div>
        <p className="mb-1 text-[12px] font-semibold text-foreground">Industry</p>
        <p className="text-sm">{label(industry?.label) ?? tenant.industry ?? "Not set"}</p>
      </div>
      <div>
        <p className="mb-1 text-[12px] font-semibold text-foreground">Kind of business</p>
        <p className="text-sm">{kind?.label ?? (kinds.length ? "Not chosen yet" : "—")}</p>
      </div>
      <p className="text-[11px] text-muted sm:col-span-2">Your industry decides which modules your business starts with. To change it, contact Pesaa support.</p>
    </div>
  );
}

/** Business Settings › Approvals: who may approve whose work. The owner may always approve their own steps (production included); the
 *  backend audits every such approval and marks it "Self-approved". Everyone else always needs a second person. */
function ApprovalsCard() {
  return (
    <SettingsCard title="Approvals" description="Who may approve whose work." icon={ShieldCheck}>
      <div className="py-3">
        <p className="text-sm font-semibold text-foreground">The owner can approve everything, including their own records</p>
        <p className="mt-0.5 text-xs text-muted">Production orders, recipes, batch release, meter readings, stock adjustments and returns. Every time the owner approves their own record it is written to the audit log and marked &ldquo;Self-approved&rdquo;. Administrators, managers and everyone else always need a second person.</p>
      </div>
    </SettingsCard>
  );
}

export default function GeneralSettingsPage() {
  const { data: tenant } = useCurrentTenant();
  const { hasPermission, user } = useAuth();
  const isMaker = useMyEntitlements().data?.features?.manufacturer === true;
  const isOwner = (user?.role ?? "").toLowerCase() === "owner";
  return (
    <div className="space-y-4">
      {isOwner && isMaker && <ApprovalsCard />}
      {hasPermission("discounts:settings") && <SettingsCard title="Sales Settings" description="Optional pricing and promotion features." icon={Store}><Link href="/sales/discounts?tab=Settings"><Button variant="secondary">Discounts &amp; Promotions</Button></Link></SettingsCard>}
      {tenant ? <BusinessInfoForm tenant={tenant} /> : <PageLoader variant="compact" />}
    </div>
  );
}
