"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, Minus, Plus, Store } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Field, FieldErrors, Input, Select } from "@/components/ui/Form";
import { FormErrorSummary } from "@/components/ui/FormKit";
import { PageLoader } from "@/components/ui/PageLoader";
import { hrefOf, rememberBranchCount, storedBranchCount } from "@/components/onboarding/steps";
import { fieldErrorsOf } from "@/lib/api/errors";
import { useCurrentTenant, useMyBranches, useOnboarding, useUpdateMyBranch, useUpdateMyTenant } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";
import { useSubmit } from "@/lib/useSubmit";

type Form = {
  name: string; business_type: string; industry: string; industry_other: string; business_kind: string; business_category: string; employee_count: string;
  business_location: string; branches: string; main_branch: string; heard_about: string;
};

/** A saved industry that isn't one of the listed values was typed under "Other": show it there again. */
const industryOf = (saved: string | null | undefined, list?: { value: string }[]) =>
  !saved ? { industry: "", industry_other: "" }
  : !list || list.some(i => i.value === saved) ? { industry: saved, industry_other: "" }
  : { industry: "Other", industry_other: saved };

const BRANCH_CHOICES = ["1", "2", "3", "more"] as const;

/** Step 2, Business details: what used to be the second page of the signup form. */
export default function BusinessStep() {
  const { user } = useAuth();
  const router = useRouter();
  const tenant = useCurrentTenant();
  const onboarding = useOnboarding();
  const opts = onboarding.data?.options;
  const branches = useMyBranches();
  const update = useUpdateMyTenant();
  const updateBranch = useUpdateMyBranch();
  const [form, setForm] = useState<Form | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const t = tenant.data;
  const main = branches.data?.items.find(b => b.is_main);
  const placeholderName = !!t && !!user?.name && t.name === `${user.name.split(" ")[0]}'s business`;
  const v: Form = form ?? {
    name: placeholderName ? "" : t?.name ?? "", business_type: t?.business_type ?? "", ...industryOf(t?.industry, opts?.industries), business_kind: t?.business_kind ?? "",
    business_category: t?.business_category ?? "", employee_count: t?.employee_count ?? "", business_location: t?.business_location ?? "",
    branches: String(storedBranchCount() ?? branches.data?.total ?? 1), main_branch: main?.name ?? "", heard_about: t?.heard_about ?? "",
  };
  // The kinds of business for the chosen industry (Other, typed or not, has one, so it is not asked).
  const kinds = v.industry ? opts?.business_kinds[v.industry] ?? opts?.business_kinds.Other ?? [] : [];
  const count = Number(v.branches) || 0;
  const many = count > 3 || v.branches === "";
  const set = <K extends keyof Form>(key: K, value: Form[K]) => { setForm({ ...v, [key]: value }); setErrors(e => ({ ...e, [key]: "" })); };

  const save = useSubmit(async () => {
    if (!t) return;
    rememberBranchCount(Number(v.branches));
    await update.mutateAsync({ id: t.id, data: {
      name: v.name.trim(), business_type: v.business_type, industry: v.industry === "Other" ? v.industry_other.trim() : v.industry, business_kind: kinds.length === 1 ? kinds[0].value : v.business_kind, business_category: v.business_category,
      employee_count: v.employee_count, business_location: v.business_location.trim(),
      heard_about: v.heard_about || null,
    } });
    if (Number(v.branches) > 1 && main && v.main_branch.trim() && v.main_branch.trim() !== main.name) {
      await updateBranch.mutateAsync({ id: main.id, data: { name: v.main_branch.trim() } });
    }
  }, { success: "Business details saved", onSuccess: () => router.push(hrefOf("plan")) });

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const missing: Record<string, string> = {};
    if (v.name.trim().length < 2) missing.name = "Enter your business name (at least 2 characters).";
    if (!v.business_type) missing.business_type = "Select your business type.";
    if (!v.industry) missing.industry = "Select your industry.";
    else if (v.industry === "Other" && v.industry_other.trim().length < 2) missing.industry_other = "Tell us your industry (at least 2 characters).";
    if (v.industry && kinds.length > 1 && !kinds.some(k => k.value === v.business_kind)) missing.business_kind = "Choose what kind of business it is.";
    if (!(Number(v.branches) >= 1)) missing.branches = "Enter how many branches you have.";
    if (!v.business_category) missing.business_category = "Select what you sell.";
    if (!v.employee_count) missing.employee_count = "Select how many people work there.";
    if (v.business_location.trim().length < 3) missing.business_location = "Enter where the business is (at least 3 characters).";
    setErrors(missing);
    if (Object.keys(missing).length) {
      document.querySelector<HTMLElement>(`[data-field="${Object.keys(missing)[0]}"], [name="${Object.keys(missing)[0]}"]`)?.focus();
      return;
    }
    void save.submit();
  };

  if (tenant.isLoading || branches.isLoading || !opts) return <PageLoader variant="compact" />;
  const shown = { ...fieldErrorsOf(save.error), ...Object.fromEntries(Object.entries(errors).filter(([, m]) => m)) };

  return <form className="mx-auto w-full max-w-2xl space-y-6" onSubmit={submit} noValidate>
    <div><h2 className="text-xl font-bold text-foreground">Tell us about your business</h2><p className="mt-1 text-sm text-muted">We use this to set Pesaa up for the way you work. You can change it later in Settings.</p></div>
    <FormErrorSummary error={save.error} errors={Object.values(errors).filter(Boolean)} />
    <FieldErrors errors={shown}>
      <Field label="Business name" required name="name"><Input name="name" value={v.name} onChange={e => set("name", e.target.value)} autoComplete="organization" placeholder="e.g. Kigali Fresh Market" autoFocus /></Field>

      <fieldset>
        <legend className="mb-2 text-[13px] font-medium text-foreground">Business type <span className="text-(--error)">*</span></legend>
        <div className="grid gap-2.5 sm:grid-cols-2" data-field="business_type" tabIndex={-1}>
          {opts.business_types.map(bt => {
            const on = v.business_type === bt.value;
            return <label key={bt.value} className={`flex cursor-pointer items-start gap-2.5 rounded-lg border p-3 transition-colors ${on ? "border-accent bg-primary/5" : "border-border hover:border-primary/40"}`}>
              <input type="radio" name="business_type" value={bt.value} checked={on} onChange={() => set("business_type", bt.value)} className="mt-0.5 accent-[var(--primary)]" />
              <span><span className="block text-sm font-semibold text-foreground">{bt.label}</span><span className="block text-xs text-muted">{bt.description}</span></span>
            </label>;
          })}
        </div>
        {errors.business_type && <p className="mt-1.5 text-xs text-(--error)">{errors.business_type}</p>}
      </fieldset>

      <div className="grid gap-5 sm:grid-cols-2">
        <div className="min-w-0"><Field label="Industry" required name="industry" className="min-w-0"><Select name="industry" className="w-full min-w-0 truncate" title={opts.industries.find(i => i.value === v.industry)?.label} value={v.industry} onChange={e => { setForm({ ...v, industry: e.target.value, business_kind: "" }); setErrors(x => ({ ...x, industry: "", business_kind: "" })); }}><option value="">Select</option>{opts.industries.map(i => <option key={i.value} value={i.value}>{i.label}</option>)}</Select></Field>
          {v.industry === "Other" && <Field label="Your industry" required name="industry_other" className="mt-3"><Input name="industry_other" value={v.industry_other} onChange={e => set("industry_other", e.target.value)} maxLength={60} placeholder="e.g. Bakery, Car wash, Printing" autoFocus /></Field>}</div>
        <Field label="What you sell" required name="business_category"><Select name="business_category" value={v.business_category} onChange={e => set("business_category", e.target.value)}><option value="">Select</option>{opts.business_categories.map(c => <option key={c} value={c}>{c}</option>)}</Select></Field>
      </div>
      {kinds.length > 1 && <fieldset data-field="business_kind" tabIndex={-1}>
        <legend className="mb-2 text-[13px] font-medium text-foreground">What kind of business? <span className="text-(--error)" aria-hidden="true">*</span></legend>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {kinds.map(k => {
            const on = v.business_kind === k.value;
            return <label key={k.value} className={`flex min-h-11 cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2 text-sm transition-colors focus-within:ring-2 focus-within:ring-accent/30 ${on ? "border-accent bg-primary/5 font-semibold text-foreground" : "border-border text-foreground hover:border-primary/40"}`}>
              <input type="radio" name="business_kind" value={k.value} checked={on} onChange={() => set("business_kind", k.value)} className="accent-[var(--primary)]" />{k.label}
            </label>;
          })}
        </div>
        {errors.business_kind && <p className="mt-1.5 text-xs text-(--error)">{errors.business_kind}</p>}
      </fieldset>}
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Number of employees" required name="employee_count"><Select name="employee_count" value={v.employee_count} onChange={e => set("employee_count", e.target.value)}><option value="">Select</option>{opts.employee_counts.map(c => <option key={c} value={c}>{c}</option>)}</Select></Field>
        <Field label="Business location" required name="business_location"><Input name="business_location" value={v.business_location} onChange={e => set("business_location", e.target.value)} placeholder="e.g. Kigali, Rwanda" autoComplete="address-level2" /></Field>
      </div>

      <fieldset data-field="branches" className="rounded-xl border border-border bg-surface/60 p-4 sm:p-5">
        <legend className="sr-only">How many branches does your business have?</legend>
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-accent"><Store size={18} aria-hidden="true" /></span>
          <div><p className="text-sm font-semibold text-foreground" aria-hidden="true">How many branches does your business have?</p><p className="mt-0.5 text-xs text-muted">Count every shop, store or office, including the main one.</p></div>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <div role="radiogroup" aria-label="Number of branches" className="inline-flex rounded-lg border border-border bg-card p-1">
            {BRANCH_CHOICES.map(opt => { const on = opt === "more" ? many : v.branches === opt; return <label key={opt} className={`flex h-9 min-w-12 cursor-pointer items-center justify-center rounded-md px-3.5 text-sm font-semibold transition-colors focus-within:ring-2 focus-within:ring-accent/40 ${on ? "bg-primary text-primary-foreground shadow-sm" : "text-muted hover:bg-surface hover:text-foreground"}`}>
              <input type="radio" name="branches" className="sr-only" checked={on} onChange={() => set("branches", opt === "more" ? (many ? v.branches : "4") : opt)} />{opt === "more" ? "4+" : opt}
            </label>; })}
          </div>
          {many && <div className="inline-flex h-11 items-center rounded-lg border border-border bg-card">
            <button type="button" aria-label="One branch fewer" disabled={count <= 4} onClick={() => set("branches", String(count - 1))} className="flex h-full w-10 items-center justify-center rounded-l-lg text-muted transition-colors hover:bg-surface hover:text-foreground disabled:opacity-40"><Minus size={16} aria-hidden="true" /></button>
            <label className="flex items-baseline gap-1 px-1"><input inputMode="numeric" aria-label="Exact number of branches" value={v.branches} onChange={e => set("branches", e.target.value.replace(/\D/g, "").slice(0, 3))} onBlur={() => { if (count < 4) set("branches", "4"); }} className="w-10 bg-transparent text-center text-sm font-bold text-foreground outline-none" /><span className="text-xs text-muted">branches</span></label>
            <button type="button" aria-label="One branch more" disabled={count >= 999} onClick={() => set("branches", String(count + 1))} className="flex h-full w-10 items-center justify-center rounded-r-lg text-muted transition-colors hover:bg-surface hover:text-foreground disabled:opacity-40"><Plus size={16} aria-hidden="true" /></button>
          </div>}
        </div>
        {errors.branches && <p className="mt-2 text-xs text-(--error)">{errors.branches}</p>}
        {count > 1 && main && <div className="mt-5 border-t border-border pt-4">
          <Field label="Name your main branch" name="main_branch" hint="You’ll add the other branches after setup, in Settings › Branches." className="max-w-sm"><Input value={v.main_branch} onChange={e => set("main_branch", e.target.value)} placeholder="e.g. Kigali HQ, Main Store" /></Field>
        </div>}
      </fieldset>

      <div className="max-w-sm">
        <Field label="How did you hear about us?" name="heard_about"><Select value={v.heard_about} onChange={e => set("heard_about", e.target.value)}><option value="">Select</option>{opts.heard_about.map(h => <option key={h} value={h}>{h}</option>)}</Select></Field>
      </div>
    </FieldErrors>

    <div className="flex flex-wrap justify-between gap-3 border-t border-border pt-5">
      <Button type="button" variant="secondary" onClick={() => router.push(hrefOf("welcome"))}><ArrowLeft size={16} aria-hidden="true" />Back</Button>
      <Button type="submit" loading={save.busy} loadingLabel="Saving…">Save and continue<ArrowRight size={16} aria-hidden="true" /></Button>
    </div>
  </form>;
}
