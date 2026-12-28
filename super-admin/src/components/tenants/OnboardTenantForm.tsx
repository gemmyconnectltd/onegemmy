"use client";

import { useState, type ReactNode } from "react";
import { Field, Input, Select, FormFooter } from "@/components/ui/Form";
import {
  BUSINESS_CATEGORIES, BUSINESS_TYPES, CONTACT_OPTIONS, EMPLOYEE_COUNTS, HEARD_ABOUT, INDUSTRIES, SIGNUP_COUNTRIES,
  isEmail, isName, isReferral, phoneDigits, type OnboardPayload, type PreferredContact,
} from "@/lib/registration";

export type { OnboardPayload };


const EMPTY = {
  ownerName: "", ownerEmail: "", phone: "", contact: "whatsapp" as PreferredContact, country: "Rwanda",
  name: "", slug: "", businessType: "", industry: "", category: "", employees: "", location: "",
  multiBranch: false, mainBranch: "", heardAbout: "", referral: "",
};

const slugify = (v: string) => v.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-3">
      <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">{title}</legend>
      {children}
    </fieldset>
  );
}

/** Onboarding a business by hand asks for the same details as the public signup form, so both kinds of business carry the
 *  same information (industry, size, contact preference, currency from the country, main branch, where they found us).
 *  No password: the owner receives an invite with a temporary one. */
export function OnboardTenantForm({ busy, plan, onCancel, onSubmit, onDirty }: {
  busy: boolean; plan: ReactNode; onCancel: () => void; onSubmit: (payload: OnboardPayload) => void; onDirty?: (dirty: boolean) => void;
}) {
  const [f, setF] = useState(EMPTY);
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof EMPTY>) => { const next = { ...f, ...patch }; setF(next); onDirty?.(JSON.stringify(next) !== JSON.stringify(EMPTY)); };
  const country = SIGNUP_COUNTRIES.find((c) => c.name === f.country);
  const digits = phoneDigits(f.phone);

  const problems: Record<string, string | null> = {
    ownerName: isName(f.ownerName) ? null : "Enter the owner's full name (letters only).",
    ownerEmail: isEmail(f.ownerEmail) ? null : "Enter a valid email address.",
    phone: digits >= 6 && digits <= 15 ? null : "Enter a phone number of 6 to 15 digits.",
    name: f.name.trim().length >= 2 ? null : "Business name must be at least 2 characters.",
    slug: f.slug.trim() ? null : "Enter a slug.",
    businessType: f.businessType ? null : "Choose a business type.",
    industry: f.industry ? null : "Choose an industry.",
    category: f.category ? null : "Choose a business category.",
    employees: f.employees ? null : "Choose the number of employees.",
    location: f.location.trim().length >= 3 ? null : "Enter the business location (at least 3 characters).",
    referral: isReferral(f.referral) ? null : "3 to 20 letters, numbers, hyphens or underscores.",
  };
  const shown = (k: string) => (tried ? problems[k] ?? undefined : undefined);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setTried(true);
    if (Object.values(problems).some(Boolean)) return;
    onSubmit({
      owner_full_name: f.ownerName.trim(), owner_email: f.ownerEmail.trim(),
      phone: `${country?.dial ?? ""} ${f.phone.trim()}`.trim(), preferred_contact: f.contact,
      name: f.name.trim(), slug: f.slug.trim(), country: f.country, currency: country?.currency,
      business_type: f.businessType, industry: f.industry, business_category: f.category, employee_count: f.employees,
      business_location: f.location.trim(),
      main_branch_name: f.multiBranch && f.mainBranch.trim() ? f.mainBranch.trim() : undefined,
      heard_about: f.heardAbout || undefined, referral_code: f.referral || undefined,
    });
  };

  const choice = (on: boolean) => `rounded-lg border px-3 py-2.5 text-left transition-colors ${on ? "border-accent bg-accent/5" : "border-border hover:border-foreground/20"}`;

  return (
    <form onSubmit={submit} noValidate className="space-y-6 p-5">
      <Section title="Owner">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Full name" required hint={shown("ownerName")}><Input value={f.ownerName} onChange={(e) => set({ ownerName: e.target.value })} placeholder="John Doe" autoComplete="off" /></Field>
          <Field label="Email" required hint={shown("ownerEmail") ?? "The invite with a temporary password goes here. Check it for typos."}><Input type="email" value={f.ownerEmail} onChange={(e) => set({ ownerEmail: e.target.value })} placeholder="owner@company.com" autoComplete="off" /></Field>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Country" required hint={country?.currency ? `Business currency: ${country.currency}` : "Currency defaults to RWF."}>
            <Select value={f.country} onChange={(e) => set({ country: e.target.value })}>{SIGNUP_COUNTRIES.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}</Select>
          </Field>
          <Field label="Phone number" required hint={shown("phone")}>
            <div className="flex items-stretch gap-2">
              <span className="flex shrink-0 items-center rounded-lg border border-border bg-surface px-3 text-sm text-muted tabular-nums">{country?.dial ?? "+"}</span>
              <Input inputMode="tel" aria-label="Phone number" value={f.phone} onChange={(e) => set({ phone: e.target.value.replace(/[^0-9\s-]/g, "") })} placeholder="712 123 456" />
            </div>
          </Field>
        </div>
        <div role="radiogroup" aria-label="How should we contact them?">
          <p className="mb-1 text-[13px] font-medium text-foreground">How should we contact them? <span className="text-red-500">*</span></p>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {CONTACT_OPTIONS.map(([value, label]) => (
              <label key={value} className={`flex min-h-11 cursor-pointer items-center gap-2 text-[13px] font-medium text-foreground ${choice(f.contact === value)}`}>
                <input type="radio" name="preferred_contact" value={value} checked={f.contact === value} onChange={() => set({ contact: value })} className="h-4 w-4 accent-[var(--accent)]" />
                {label}
              </label>
            ))}
          </div>
        </div>
      </Section>

      <Section title="Business">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Business name" required hint={shown("name")}><Input value={f.name} onChange={(e) => set({ name: e.target.value, slug: slugify(e.target.value) })} placeholder="Acme Corp" /></Field>
          <Field label="Slug (URL identifier)" required hint={shown("slug")}><Input value={f.slug} onChange={(e) => set({ slug: e.target.value })} placeholder="acme-corp" /></Field>
        </div>
        <div role="radiogroup" aria-label="Business type">
          <p className="mb-1 text-[13px] font-medium text-foreground">Business type <span className="text-red-500">*</span></p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {BUSINESS_TYPES.map((bt) => (
              <button key={bt.value} type="button" role="radio" aria-checked={f.businessType === bt.value} onClick={() => set({ businessType: bt.value })} className={choice(f.businessType === bt.value)}>
                <span className="block text-[13px] font-semibold text-foreground">{bt.label}</span>
                <span className="block text-[11px] text-muted">{bt.desc}</span>
              </button>
            ))}
          </div>
          {shown("businessType") && <p className="mt-1 text-[11px] text-muted">{shown("businessType")}</p>}
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Field label="Industry" required hint={shown("industry")}><Select className="w-full min-w-0 truncate" value={f.industry} onChange={(e) => set({ industry: e.target.value })}><option value="">Select</option>{INDUSTRIES.map((i) => <option key={i.value} value={i.value}>{i.label}</option>)}</Select></Field>
          <Field label="Business category" required hint={shown("category")}><Select value={f.category} onChange={(e) => set({ category: e.target.value })}><option value="">Select</option>{BUSINESS_CATEGORIES.map((c) => <option key={c}>{c}</option>)}</Select></Field>
          <Field label="Number of employees" required hint={shown("employees")}><Select value={f.employees} onChange={(e) => set({ employees: e.target.value })}><option value="">Select</option>{EMPLOYEE_COUNTS.map((c) => <option key={c}>{c}</option>)}</Select></Field>
        </div>
        <Field label="Business location" required hint={shown("location")}><Input value={f.location} onChange={(e) => set({ location: e.target.value })} placeholder="e.g. Kigali, Rwanda" /></Field>
        <div>
          <p className="mb-1 text-[13px] font-medium text-foreground">Does the business have multiple branches?</p>
          <div className="grid grid-cols-2 gap-2">
            {([true, false] as const).map((v) => (
              <button key={String(v)} type="button" aria-pressed={f.multiBranch === v} onClick={() => set({ multiBranch: v, ...(v ? {} : { mainBranch: "" }) })} className={`${choice(f.multiBranch === v)} text-center text-[13px] font-semibold`}>{v ? "Yes" : "No"}</button>
            ))}
          </div>
          {f.multiBranch && <Field label="Name the main branch" className="mt-3" hint="Without a name, it is called Main Branch."><Input value={f.mainBranch} onChange={(e) => set({ mainBranch: e.target.value })} placeholder="e.g. Kigali HQ, Main Store" /></Field>}
        </div>
      </Section>

      <Section title="Plan and source">
        {plan}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="How did they hear about us?"><Select value={f.heardAbout} onChange={(e) => set({ heardAbout: e.target.value })}><option value="">Select</option>{HEARD_ABOUT.map((h) => <option key={h}>{h}</option>)}</Select></Field>
          <Field label="Referral code" hint={shown("referral")}><Input value={f.referral} maxLength={20} onChange={(e) => set({ referral: e.target.value.replace(/[^A-Za-z0-9\-_]/g, "") })} placeholder="e.g. FRIEND2024" /></Field>
        </div>
      </Section>

      {tried && Object.values(problems).some(Boolean) && <p role="alert" className="text-sm text-muted">Some details are missing. They are marked above.</p>}
      <FormFooter submitLabel={busy ? "Creating…" : "Create Tenant"} onCancel={onCancel} disabled={busy} />
    </form>
  );
}
