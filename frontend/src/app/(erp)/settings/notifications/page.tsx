"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { useState } from "react";
import { Bell, Mail, Send, Trash2, Users } from "lucide-react";
import { SettingRow, SettingsCard } from "@/components/settings/parts";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";
import { notificationsApi, useNotificationAction, useNotificationAdmin, useNotificationDeliveries, type NotificationEventRule } from "@/lib/api/notifications";
import { toast } from "@/lib/feedback";
import { cn } from "@/lib/utils";

const TABS = ["General", "Email recipients", "Event rules", "History"] as const;
const HOURS = Array.from({ length: 24 }, (_, h) => h);
const STATUS = { sent: "pesaa-badge-success", queued: "pesaa-badge-neutral", failed: "pesaa-badge-error" } as const;

/** Business Settings → Notifications: what notifies whom, in the app and by email, and every email sent. */
export default function NotificationsSettingsPage() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("General");
  const q = useNotificationAdmin();
  const d = q.data;
  const fail = (e: unknown) => toast(apiErrorMessage(e, "Could not save"), "error");
  const saveSettings = useNotificationAction(notificationsApi.saveSettings);
  const saveRule = useNotificationAction(({ event, ...r }: NotificationEventRule) => notificationsApi.saveRule(event, r));
  const addRecipient = useNotificationAction(notificationsApi.addRecipient);
  const removeRecipient = useNotificationAction(notificationsApi.removeRecipient);
  const testEmail = useNotificationAction(() => notificationsApi.testEmail());
  const [person, setPerson] = useState("");
  const [event, setEvent] = useState("");
  if (q.isLoading || q.error || !d) return <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} />;
  const s = d.settings;
  const set = (patch: Partial<typeof s>) => saveSettings.mutate(patch, { onError: fail, onSuccess: () => toast("Saved") });
  const rule = (r: NotificationEventRule, patch: Partial<NotificationEventRule>) => saveRule.mutate({ ...r, ...patch }, { onError: fail });
  const eventLabel = (e: string | null) => (e ? d.events.find((x) => x.event === e)?.label ?? e : "Every event");

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Notification settings" className="no-scrollbar flex gap-1 overflow-x-auto">
        {TABS.map((t) => <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
          className={cn("shrink-0 rounded-lg px-3 py-2 text-sm font-semibold", tab === t ? "bg-accent/10 text-accent" : "text-muted hover:bg-surface hover:text-foreground")}>{t}</button>)}
      </div>

      {tab === "General" && <div className="grid items-start gap-4 lg:grid-cols-2">
        <SettingsCard title="Notifications" description="Turn notifications on or off for the whole business." icon={Bell}>
          <SettingRow label="Notifications" hint="Off: nobody is notified about anything."><Toggle checked={s.enabled} onChange={(v) => set({ enabled: v })} label="Notifications" /></SettingRow>
          <SettingRow label="In the app" hint="The bell and the Notifications page."><Toggle checked={s.in_app} disabled={!s.enabled} onChange={(v) => set({ in_app: v })} label="In-app notifications" /></SettingRow>
          <SettingRow label="By email" hint="Only for events set to email in Event rules."><Toggle checked={s.email} disabled={!s.enabled} onChange={(v) => set({ email: v })} label="Email notifications" /></SettingRow>
        </SettingsCard>
        <SettingsCard title="Email delivery hours" description="Emails wait until this window; in-app notifications arrive at once." icon={Mail}>
          <SettingRow label="Send emails" hint="Any time, or only between two hours (server time).">
            <div className="flex items-center gap-2">
              <Select aria-label="From" className="w-24" value={s.email_from_hour ?? ""} onChange={(e) => set({ email_from_hour: e.target.value === "" ? null : Number(e.target.value), email_to_hour: e.target.value === "" ? null : s.email_to_hour ?? 18 })}>
                <option value="">Any time</option>{HOURS.map((h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}</Select>
              {s.email_from_hour != null && <><span className="text-xs text-muted">to</span>
                <Select aria-label="To" className="w-24" value={s.email_to_hour ?? 18} onChange={(e) => set({ email_to_hour: Number(e.target.value) })}>{HOURS.map((h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}</Select></>}
            </div>
          </SettingRow>
          <SettingRow label="Test email" hint="Sends one to you within a minute; it shows in History.">
            <Button variant="outline" size="sm" loading={testEmail.isPending} onClick={() => testEmail.mutate(undefined, { onSuccess: () => toast("Test email queued"), onError: fail })}><Send size={14} />Send test</Button>
          </SettingRow>
        </SettingsCard>
      </div>}

      {tab === "Email recipients" && <SettingsCard title="Named recipients" description="People who also receive an event (or every event), besides the roles in Event rules." icon={Users}>
        <div className="flex flex-wrap items-end gap-2 py-3">
          <Select aria-label="Person" className="w-full sm:w-56" value={person} onChange={(e) => setPerson(e.target.value)}>
            <option value="">Choose a person</option>{d.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>
          <Select aria-label="Event" className="w-full sm:w-64" value={event} onChange={(e) => setEvent(e.target.value)}>
            <option value="">Every event</option>{d.events.map((x) => <option key={x.event} value={x.event}>{x.label}</option>)}</Select>
          <Button disabled={!person} loading={addRecipient.isPending} onClick={() => addRecipient.mutate({ user_id: person, event: event || null, branch_id: null }, { onSuccess: () => { setPerson(""); toast("Recipient added"); }, onError: fail })}>Add</Button>
        </div>
        {!d.recipients.length ? <p className="pb-4 text-sm text-muted">No named recipients. Roles in Event rules decide who is told.</p> : (
          <ul className="divide-y divide-border rounded-lg border border-border">
            {d.recipients.map((r) => {
              const p = d.people.find((x) => x.id === r.user_id);
              return <li key={r.id} className="flex items-center justify-between gap-3 px-3 py-2.5 text-sm">
                <span className="min-w-0"><span className="block truncate font-medium">{p?.name ?? "Removed person"}</span><span className="block truncate text-xs text-muted">{p?.email} · {eventLabel(r.event)}</span></span>
                <Button variant="ghost" size="icon-lg" aria-label={`Remove ${p?.name ?? "recipient"}`} onClick={() => removeRecipient.mutate(r.id, { onError: fail })}><Trash2 size={15} /></Button>
              </li>;
            })}
          </ul>)}
      </SettingsCard>}

      {tab === "Event rules" && <div className="overflow-hidden rounded-xl border border-border bg-card">
        <TableScroll label="Event rules">
          <table className="w-full min-w-[760px] text-sm">
            <thead><tr><th className="text-left">Event</th><th>In app</th><th>Email</th><th className="text-left">Roles told</th><th className="text-left">Branches</th><th className="text-left">Severity</th></tr></thead>
            <tbody>{d.events.map((r) => (
              <tr key={r.event} className="align-top">
                <td><p className="font-semibold">{r.label}</p><p className="text-xs capitalize text-muted">{r.category}{r.note ? ` · ${r.note}` : ""}</p></td>
                <td className="text-center"><span className="inline-flex"><Toggle size="sm" checked={r.in_app} onChange={(v) => rule(r, { in_app: v })} label={`${r.label} in the app`} /></span></td>
                <td className="text-center"><span className="inline-flex"><Toggle size="sm" checked={r.email} onChange={(v) => rule(r, { email: v })} label={`${r.label} by email`} /></span></td>
                <td><div className="flex max-w-xs flex-wrap gap-1">{d.roles.map((role) => {
                  const on = r.roles.includes(role);
                  return <button key={role} type="button" aria-pressed={on} onClick={() => rule(r, { roles: on ? r.roles.filter((x) => x !== role) : [...r.roles, role] })}
                    className={cn("rounded-full border px-2 py-0.5 text-[11px] font-medium", on ? "border-accent bg-accent/10 text-accent" : "border-border text-muted hover:text-foreground")}>{role}</button>;
                })}</div></td>
                <td><Select aria-label={`${r.label} branches`} className="h-9 w-40" value={r.branch_scope} onChange={(e) => rule(r, { branch_scope: e.target.value as "branch" | "all" })}>
                  <option value="branch">The event&apos;s branch</option><option value="all">Every branch</option></Select></td>
                <td><Select aria-label={`${r.label} severity`} className="h-9 w-28" value={r.severity} onChange={(e) => rule(r, { severity: e.target.value as NotificationEventRule["severity"] })}>
                  <option value="info">Info</option><option value="warning">Warning</option><option value="critical">Critical</option></Select></td>
              </tr>))}</tbody>
          </table>
        </TableScroll>
      </div>}

      {tab === "History" && <History />}
    </div>
  );
}

function History() {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");
  const q = useNotificationDeliveries(page, status || undefined);
  const retry = useNotificationAction(notificationsApi.retry);
  const rows = q.data?.data.items ?? [];
  return (
    <div className="overflow-hidden rounded-xl border border-border bg-card">
      <div className="flex items-center gap-2 border-b border-border p-3">
        <Select aria-label="Status" className="w-40" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">Every email</option><option value="sent">Sent</option><option value="queued">Waiting</option><option value="failed">Failed</option></Select>
      </div>
      {q.isLoading || q.error || !rows.length ? <div className="p-4"><TableState loading={q.isLoading} error={q.error} empty={!rows.length} filtered={!!status} onClearFilters={() => setStatus("")} title="No emails yet" hint="Emails sent for notifications are listed here." /></div> : <>
        <TableScroll label="Email history" mobileLayout="cards">
          <table className="w-full min-w-[720px] text-sm">
            <thead><tr><th className="text-left">Event</th><th className="text-left">Recipient</th><th className="text-left">Status</th><th className="text-left">When</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}>
                <td><p className="font-medium">{r.event}</p><p className="max-w-xs truncate text-xs text-muted">{r.subject}</p></td>
                <td className="text-xs">{r.email}</td>
                <td><span className={`pesaa-badge ${STATUS[r.status]}`}>{r.status === "queued" ? "Waiting" : r.status === "sent" ? "Sent" : "Failed"}</span>
                  {r.attempts > 1 && <span className="ml-1 text-[11px] text-muted">{r.attempts} tries</span>}{r.error && <p className="mt-1 max-w-xs truncate text-xs text-(--error)" title={r.error}>{r.error}</p>}</td>
                <td className="whitespace-nowrap text-xs text-muted">{new Date(r.sent_at ?? r.created_at).toLocaleString()}</td>
                <td className="text-right">{r.status === "failed" && <Button size="sm" variant="outline" onClick={() => retry.mutate(r.id, { onSuccess: () => toast("Queued again") })}>Retry</Button>}</td>
              </tr>))}</tbody>
          </table>
        </TableScroll>
        <Pagination page={page} pageSize={20} total={q.data?.data.total ?? 0} onPageChange={setPage} itemLabel="emails" />
      </>}
    </div>
  );
}
