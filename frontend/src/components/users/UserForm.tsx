"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Field, FormFooter, Input, Select } from "@/components/ui/Form";
import type { CompanyRole } from "@/lib/api/companyRoles";
import { useCompanyRoles } from "@/lib/api/hooks";

/** The team member form and its rules, shared by Settings › Users and the Get set up step's "Invite your team" window. */

export const ROLE_HELP: Record<string, string> = {
  viewer: "Can look at information but not change anything.",
  cashier: "Runs the till: sells, takes payment and looks up products and customers.",
  accountant: "Keeps the books: accounting, expenses, tax and banking. No stock or staff changes.",
  "inventory officer": "Looks after stock: products, receiving and counts. No finance access.",
  member: "Everyday work: create, view and edit records. Can't delete or approve.",
  "branch manager": "Runs a location, including deleting and approving. Not users, billing or settings.",
  "general manager": "Runs the business day to day. Not roles, billing or company settings.",
  "factory manager": "Manufacturing and the stock it uses.",
  admin: "Full access to everything, including users and billing. Give this sparingly.",
  "owner/ceo": "Full access to everything, including users and billing. Give this sparingly.",
};
export const EMPTY_FORM = { full_name: "", email: "", phone: "", role: "viewer", branch_id: "", branch_ids: [] as string[], restrict_branches: false, password: "" };

/** A random 10-character password that is easy to read out (no 0/O, 1/l/I). */
export const makePassword = () => {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
  const bytes = crypto.getRandomValues(new Uint8Array(10));
  return Array.from(bytes, (b) => chars[b % chars.length]).join("");
};

/** A password an owner chooses for someone else: at least 6 characters, no spaces at either end (the server checks the same). */
export const passwordProblem = (p: string) => !p ? null : p.length < 6 ? "The password must be at least 6 characters" : p !== p.trim() ? "The password can't start or end with a space" : null;

/** Why a new user can't be created yet, or null when the form is ready. */
export function newUserProblem(form: UserFormValues): string | null {
  if (!form.full_name.trim() || !form.email.trim()) return "Name and email are required";
  if (form.restrict_branches && !form.branch_ids.length && !form.branch_id) return "Choose at least one branch for this person, or untick \"Restrict to assigned branches\".";
  return passwordProblem(form.password);
}

/** The create-user request for the form. */
export const newUserPayload = (form: UserFormValues) => ({
  email: form.email.trim(),
  full_name: form.full_name.trim(),
  phone: form.phone.trim() || null,
  role: form.role,
  branch_id: form.branch_id || null,
  branch_ids: form.restrict_branches ? [...new Set([...form.branch_ids, ...(form.branch_id ? [form.branch_id] : [])])] : null,
  password: form.password || null,
});

export type UserFormValues = typeof EMPTY_FORM;

export function UserForm({
  form, setForm, branches, formError, onSubmit, label, lockedEmail, onCancel,
}: {
  form: UserFormValues;
  setForm: (f: UserFormValues) => void;
  branches: { id: string; name: string }[];
  formError: string | null;
  onSubmit: (e: React.FormEvent) => void;
  label: string;
  lockedEmail?: boolean;
  onCancel: () => void;
}) {
  const [rolePage, setRolePage] = useState(1);
  const roles = useCompanyRoles(rolePage);
  return (
    <form onSubmit={onSubmit} className="p-5 space-y-4">
      <Field label="Full Name" required>
        <Input
          autoFocus
          value={form.full_name}
          onChange={(e) => setForm({ ...form, full_name: e.target.value })}
          placeholder="e.g. John Doe"
        />
      </Field>
      <Field
        label="Email Address"
        required={!lockedEmail}
        hint={lockedEmail ? "Email is the sign-in identity and can't be changed here." : "They sign in with this email. The password is emailed here too."}
      >
        <Input
          type="email"
          value={form.email}
          disabled={lockedEmail}
          onChange={(e) => setForm({ ...form, email: e.target.value })}
          placeholder="user@example.com"
        />
      </Field>
      {!lockedEmail && (
        <Field label="Password" hint="Optional. Set one to give them directly (at least 6 characters). Leave empty and Pesaa creates one and emails it.">
          <div className="flex gap-2">
            <Input type="text" autoComplete="new-password" spellCheck={false} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} placeholder="Leave empty to email one" />
            <Button type="button" variant="outline" onClick={() => setForm({ ...form, password: makePassword() })}>Generate</Button>
          </div>
        </Field>
      )}
      <Field label="Phone Number" hint="The person's own number. The company main line is separate.">
        <Input
          type="tel"
          value={form.phone}
          onChange={(e) => setForm({ ...form, phone: e.target.value })}
          placeholder="e.g. +233 20 123 4567"
        />
      </Field>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label="Role" hint={roles.data?.items.find((role) => role.name.toLowerCase() === form.role)?.description ?? ROLE_HELP[form.role] ?? "Determines what they can access."}>
          <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
            {/* The business's own roles, grouped by department, straight from its Roles & Permissions. */}
            {Object.entries((roles.data?.items ?? []).filter((role) => !["admin", "owner/ceo"].includes(role.name.toLowerCase())).reduce<Record<string, CompanyRole[]>>((groups, role) => { (groups[role.department ?? "Other"] ??= []).push(role); return groups; }, {})).sort(([a], [b]) => a.localeCompare(b)).map(([group, items]) => <optgroup key={group} label={group}>{items.sort((a, b) => a.name.localeCompare(b.name)).map((role) => <option key={role.id} value={role.name.toLowerCase()}>{role.name}</option>)}</optgroup>)}
            {!roles.data?.items.length && ["viewer", "cashier", "accountant", "inventory officer", "member", "branch manager", "general manager", "factory manager"].map((name) => <option key={name} value={name}>{name.replace(/\b\w/g, (c) => c.toUpperCase())}</option>)}
            <option value="admin">Admin — full access</option>
            <option value="owner/ceo">Owner/CEO — full access</option>
          </Select>
          {(roles.data?.total ?? 0) > 25 && <div className="mt-2 flex gap-2"><Button type="button" variant="outline" disabled={rolePage === 1} onClick={() => setRolePage(rolePage - 1)}>Previous roles</Button><Button type="button" variant="outline" disabled={rolePage * 25 >= (roles.data?.total ?? 0)} onClick={() => setRolePage(rolePage + 1)}>More roles</Button></div>}
        </Field>
        <Field label="Branch">
          <Select value={form.branch_id} onChange={(e) => { const id = e.target.value; setForm({ ...form, branch_id: id, branch_ids: form.restrict_branches && id && !form.branch_ids.includes(id) ? [...form.branch_ids, id] : form.branch_ids }); }}>
            <option value="">All branches</option>
            {branches.map((b) => (
              <option key={b.id} value={b.id}>{b.name}</option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Branch access" hint="Limit this user to selected branches, or retain access to all branches.">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.restrict_branches} onChange={(e) => setForm({ ...form, restrict_branches: e.target.checked, branch_ids: e.target.checked && form.branch_id && !form.branch_ids.includes(form.branch_id) ? [...form.branch_ids, form.branch_id] : form.branch_ids })} />Restrict to assigned branches</label>
        {form.restrict_branches && <div className="grid grid-cols-2 gap-2 pt-2">{branches.map((branch) => <label key={branch.id} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.branch_ids.includes(branch.id)} onChange={(e) => setForm({ ...form, branch_ids: e.target.checked ? [...form.branch_ids, branch.id] : form.branch_ids.filter((id) => id !== branch.id), branch_id: !e.target.checked && form.branch_id === branch.id ? "" : form.branch_id })} />{branch.name}</label>)}</div>}
      </Field>
      {formError && <p className="text-[12px] font-semibold text-red-600">{formError}</p>}
      <FormFooter
        submitLabel={label}
        onCancel={onCancel}
        disabled={!form.full_name.trim() || (!lockedEmail && !form.email.trim())}
      />
    </form>
  );
}
