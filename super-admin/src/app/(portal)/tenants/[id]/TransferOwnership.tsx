"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import { ArrowRight, KeyRound, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Input, Select, Textarea } from "@/components/ui/Form";
import type { AdminTenant, AdminUser } from "@/lib/api/admin";
import { useTenantOwnership, useTransferOwnership } from "@/lib/api/hooks";
import { fmtDateTime } from "@/lib/date";
import { Card } from "./TenantPanels";

const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.trim());
const message = (e: unknown) => (e as { detail?: string })?.detail ?? (e instanceof Error ? e.message : "Ownership could not be transferred.");

function Label({ text, hint, children }: { text: string; hint?: string; children: ReactNode }) {
  return <label className="block text-[12px] font-semibold">{text}<div className="mt-1 font-normal">{children}</div>{hint && <p className="mt-1 text-[11px] font-normal text-muted">{hint}</p>}</label>;
}
function Choice({ on, onClick, title, body }: { on: boolean; onClick: () => void; title: string; body: string }) {
  return (
    <button type="button" role="radio" aria-checked={on} onClick={onClick}
      className={`rounded-lg border px-3 py-2.5 text-left transition-colors ${on ? "border-accent bg-accent/5" : "border-border hover:border-foreground/20"}`}>
      <span className="block text-[13px] font-semibold text-foreground">{title}</span>
      <span className="block text-[11px] text-muted">{body}</span>
    </button>
  );
}

/** Moves the business from one owner's email to another in one step: the new owner gets full access, the previous one
 *  stays as an administrator or loses access, both are emailed, and the reason is kept in the history. */
export function TransferOwnershipDrawer({ tenant, users, onClose, onDone }: { tenant: AdminTenant; users: AdminUser[]; onClose: () => void; onDone?: (text: string) => void }) {
  const ownership = useTenantOwnership(tenant.id);
  const transfer = useTransferOwnership();
  const owners = ownership.data?.owners ?? [];
  const [fromId, setFromId] = useState("");
  const [mode, setMode] = useState<"member" | "email">("email");
  const [memberId, setMemberId] = useState("");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [previous, setPrevious] = useState<"admin" | "deactivate">("admin");
  const [businessEmail, setBusinessEmail] = useState(false);
  const [reason, setReason] = useState("");
  const [notify, setNotify] = useState(true);
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);

  const from = owners.find((o) => o.id === fromId) ?? (owners.length === 1 ? owners[0] : undefined);
  const ownerIds = new Set(owners.map((o) => o.id));
  const members = users.filter((u) => !ownerIds.has(u.id) && !(u.is_superuser && u.is_active));
  const member = members.find((u) => u.id === memberId);
  const typed = email.trim().toLowerCase();
  const inBusiness = mode === "email" ? users.find((u) => u.email.toLowerCase() === typed) : undefined;
  const toEmail = mode === "member" ? member?.email ?? "" : typed;
  const needsName = mode === "email" && !inBusiness;

  const problem =
    owners.length > 1 && !from ? "Choose which owner hands over." :
    !toEmail ? (mode === "member" ? "Choose the new owner." : "Enter the new owner's email.") :
    !isEmail(toEmail) ? "Enter a valid email address." :
    from && from.email.toLowerCase() === toEmail ? "That is the current owner's email." :
    inBusiness && ownerIds.has(inBusiness.id) ? "That person is already an owner." :
    needsName && name.trim().length < 2 ? "Enter the new owner's full name." :
    reason.trim().length < 5 ? "Give a reason (at least 5 characters)." :
    confirm.trim() !== tenant.name.trim() ? `Type “${tenant.name.trim()}” to confirm.` : null;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (problem || transfer.isPending) return;
    setError(null);
    transfer.mutate({ id: tenant.id, body: {
      new_owner_email: toEmail, new_owner_name: needsName ? name.trim() : undefined, from_user_id: from?.id,
      previous_owner: previous, update_business_email: businessEmail, reason: reason.trim(), confirm_name: confirm.trim(), notify,
    } }, {
      onSuccess: (r) => {
        const d = r.data;
        const emailed = d.owner.new_account ? (d.emailed.new_owner ? " The sign-in invite was emailed." : " The sign-in invite could NOT be emailed: send a password reset from Users.") : "";
        const was = d.previous_owner ? ` ${d.previous_owner.email} ${d.previous_owner.now === "admin" ? "is now an administrator" : "no longer has access"}.` : "";
        onDone?.(`${d.owner.email} now owns ${tenant.name}.${was}${emailed}`);
        onClose();
      },
      onError: (err) => setError(message(err)),
    });
  };

  return (
    <Drawer open onClose={onClose} side="center" size="wide" title="Transfer ownership" description={`Move ${tenant.name} from one owner's email to another.`}>
      <form onSubmit={submit} noValidate className="space-y-5 p-5">
        <fieldset className="space-y-2">
          <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">From</legend>
          {ownership.isLoading ? <p className="text-sm text-muted">Loading the current owner…</p>
            : owners.length === 0 ? <p className="text-sm text-muted">This business has no active owner. The person below becomes its owner.</p>
            : owners.length === 1 ? <p className="rounded-lg border border-border px-3 py-2.5 text-sm"><span className="font-semibold">{owners[0].full_name}</span> <span className="text-muted">· {owners[0].email}</span></p>
            : <Select aria-label="Owner handing over" value={fromId} onChange={(e) => setFromId(e.target.value)}><option value="">Choose the owner who hands over</option>{owners.map((o) => <option key={o.id} value={o.id}>{o.full_name} · {o.email}</option>)}</Select>}
        </fieldset>

        <fieldset className="space-y-3">
          <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">To</legend>
          <div role="radiogroup" aria-label="New owner" className="grid gap-2 sm:grid-cols-2">
            <Choice on={mode === "email"} onClick={() => setMode("email")} title="An email address" body="Anyone: a new account is created and invited if the email has none." />
            <Choice on={mode === "member"} onClick={() => setMode("member")} title="Someone already in the business" body="Promote a current team member." />
          </div>
          {mode === "email" ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <Label text="New owner's email" hint={inBusiness ? `${inBusiness.full_name} is already in this business and will be promoted.` : typed && isEmail(typed) ? "If this email has no Pesaa account, one is created and a sign-in invite with a temporary password is sent." : undefined}>
                <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="new.owner@company.com" autoComplete="off" />
              </Label>
              {needsName && <Label text="New owner's full name"><Input value={name} maxLength={255} onChange={(e) => setName(e.target.value)} placeholder="Jane Doe" autoComplete="off" /></Label>}
            </div>
          ) : (
            <Label text="Team member" hint={members.length === 0 ? "No other active team members on the first page of users. Use an email address instead." : undefined}>
              <Select value={memberId} onChange={(e) => setMemberId(e.target.value)}><option value="">Choose a team member</option>{members.map((u) => <option key={u.id} value={u.id}>{u.full_name} · {u.email}{u.is_active ? "" : " (inactive)"}</option>)}</Select>
            </Label>
          )}
        </fieldset>

        {owners.length > 0 && (
          <fieldset className="space-y-2">
            <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">The previous owner</legend>
            <div role="radiogroup" aria-label="What happens to the previous owner" className="grid gap-2 sm:grid-cols-2">
              <Choice on={previous === "admin"} onClick={() => setPrevious("admin")} title="Stays as an administrator" body="Keeps working in the business, without owner rights." />
              <Choice on={previous === "deactivate"} onClick={() => setPrevious("deactivate")} title="Loses access" body="Signed out on their next action. Their records stay." />
            </div>
          </fieldset>
        )}

        <div className="space-y-3">
          <label className="flex items-start gap-2 text-[12.5px]"><input type="checkbox" className="mt-0.5" checked={businessEmail} onChange={(e) => setBusinessEmail(e.target.checked)} /><span>Also make the new email the business&apos;s contact email (on receipts and invoices){tenant.email ? <span className="text-muted">. Now: {tenant.email}</span> : null}</span></label>
          <label className="flex items-center gap-2 text-[12.5px]"><input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} />Email both people about the change</label>
          <Label text="Reason (kept in the history)"><Textarea rows={2} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. The business was sold to Jane Doe" /></Label>
          <Label text={`Type “${tenant.name.trim()}” to confirm`}><Input value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="off" /></Label>
        </div>

        {toEmail && isEmail(toEmail) && (
          <p className="flex flex-wrap items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2.5 text-[12.5px]">
            <span className="font-semibold">{from?.email ?? "No owner"}</span><ArrowRight size={13} className="text-muted" /><span className="font-semibold">{toEmail}</span>
            <span className="text-muted">{from ? (previous === "admin" ? `· ${from.email} becomes an administrator` : `· ${from.email} loses access`) : ""}</span>
          </p>
        )}
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border pt-4">
          {problem && <p className="mr-auto text-[12px] text-muted">{problem}</p>}
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={!!problem || transfer.isPending}>{transfer.isPending ? <Loader2 size={14} className="animate-spin" /> : <KeyRound size={14} />}{transfer.isPending ? "Transferring…" : "Transfer ownership"}</Button>
        </div>
      </form>
    </Drawer>
  );
}

/** Who owns the business now, the button to transfer it, and the past transfers. */
export function OwnershipCard({ tenant, users }: { tenant: AdminTenant; users: AdminUser[] }) {
  const ownership = useTenantOwnership(tenant.id);
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const owners = ownership.data?.owners ?? [];
  const history = ownership.data?.history ?? [];
  return (
    <Card title="Ownership" action={!tenant.archived_at && <Button variant="outline" onClick={() => { setOpen(true); setDone(null); }}><KeyRound size={14} />Transfer ownership…</Button>}>
      <div className="space-y-3 text-[12.5px]">
        {done && <p role="status" className="rounded-lg border border-accent/20 bg-accent/5 px-3 py-2 text-accent">{done}</p>}
        {ownership.isLoading ? <p className="text-muted">Loading…</p>
          : ownership.isError ? <p role="alert" className="text-red-600">The owner could not be loaded.</p>
          : owners.length === 0 ? <p className="text-muted">This business has no active owner. Transfer ownership to give it one.</p>
          : <ul className="space-y-1">{owners.map((o) => <li key={o.id}><span className="font-semibold">{o.full_name}</span> <span className="text-muted">· {o.email} · {o.last_login ? `last signed in ${fmtDateTime(o.last_login)}` : "never signed in"}</span></li>)}</ul>}
        {history.length > 0 && (
          <details>
            <summary className="cursor-pointer font-semibold">Past transfers ({history.length})</summary>
            <ul className="mt-2 divide-y divide-border">{history.map((h, i) => (
              <li key={`${h.at}-${i}`} className="py-2">
                <p><span className="font-semibold">{h.from_email ?? "No owner"}</span> → <span className="font-semibold">{h.to_email}</span>{h.new_account && <span className="text-muted"> (new account)</span>}</p>
                <p className="text-muted">{h.at ? fmtDateTime(h.at) : ""}{h.by ? ` · by ${h.by}` : ""}{h.previous_owner ? ` · previous owner ${h.previous_owner === "admin" ? "kept as administrator" : "lost access"}` : ""}</p>
                {h.reason && <p className="text-muted">Reason: {h.reason}</p>}
              </li>
            ))}</ul>
          </details>
        )}
      </div>
      {open && <TransferOwnershipDrawer tenant={tenant} users={users} onClose={() => setOpen(false)} onDone={setDone} />}
    </Card>
  );
}
