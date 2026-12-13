"use client";

import Link from "next/link";
import { useState } from "react";
import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { TableWrap } from "@/components/ui/Table";
import { Toggle } from "@/components/ui/Toggle";
import { Panel, TaxPageHeader, runAction, TAX_TABLE } from "@/components/tax/shared";
import { useAccounts } from "@/lib/api/hooks";
import { taxApi, useTaxAccounts, useTaxAction, useTaxHealth, useTaxProfile } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

export default function TaxSettingsPage() {
  const { hasPermission } = useAuth();
  const canEdit = hasPermission("tax_settings:update");
  const profile = useTaxProfile();
  const accounts = useTaxAccounts();
  const health = useTaxHealth();
  const chart = useAccounts(undefined, { enabled: canEdit });
  const saveSettings = useTaxAction(taxApi.updateSettings);
  const mapAccount = useTaxAction(taxApi.mapAccount);
  const saved = profile.data?.settings;
  const [draft, setDraft] = useState<{ approvals: { payments: boolean; adjustments: boolean }; days: string } | null>(null);
  const approvals = draft?.approvals ?? saved?.approvals ?? { payments: false, adjustments: true };
  const days = draft?.days ?? String(saved?.notify_days_before ?? 5);
  const setApprovals = (a: typeof approvals) => setDraft({ approvals: a, days });
  const setDays = (d: string) => setDraft({ approvals, days: d });
  if (profile.isError) return <LoadError title="Could not load tax settings" error={profile.error} onRetry={() => profile.refetch()} />;
  const chartRows = chart.data?.items ?? [];

  return (
    <>
      <TaxPageHeader title="Tax Settings" description="Approvals, reminders and the accounts tax posts to." />
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Approvals and reminders" description="Who must check tax entries before they reach the books">
          {!profile.data ? <Skeleton className="h-32" /> : (
            <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void runAction(() => saveSettings.mutateAsync({ approvals, notify_days_before: Number(days) }), "Settings saved"); }}>
              <div className="flex items-start justify-between gap-4">
                <div><p className="text-sm font-medium">Tax payments need approval</p><p className="text-xs text-muted">Off: a recorded payment posts at once. On: a second person approves it first.</p></div>
                <Toggle checked={approvals.payments} disabled={!canEdit} onChange={(v) => setApprovals({ ...approvals, payments: v })} label="Tax payments need approval" />
              </div>
              <div className="flex items-start justify-between gap-4">
                <div><p className="text-sm font-medium">Tax adjustments need approval</p><p className="text-xs text-muted">Recommended. A second person approves each correction before its journal posts.</p></div>
                <Toggle checked={approvals.adjustments} disabled={!canEdit} onChange={(v) => setApprovals({ ...approvals, adjustments: v })} label="Tax adjustments need approval" />
              </div>
              <Field label="Remind me this many days before a deadline"><Input type="number" min={0} max={60} value={days} disabled={!canEdit} onChange={(e) => setDays(e.target.value)} className="max-w-32" /></Field>
              {canEdit && <div className="flex justify-end"><Button type="submit" loading={saveSettings.isPending} loadingLabel="Saving…">Save settings</Button></div>}
            </form>)}
        </Panel>
        <Panel title="Setup health" description="Checked against the books every time this page opens" flush>
          {!health.data ? <div className="p-4"><Skeleton className="h-32" /></div> : (
            <ul className="divide-y divide-border">{health.data.map((h) => {
              const Icon = h.ok ? CheckCircle2 : h.level === "info" ? Info : AlertTriangle;
              return <li key={h.key}><Link href={h.link} className="flex items-start gap-3 px-4 py-2.5 hover:bg-surface md:px-5">
                <Icon size={16} aria-hidden className={cn("mt-0.5 shrink-0", h.ok ? "text-(--success)" : h.level === "critical" ? "text-(--error)" : h.level === "info" ? "text-muted" : "text-(--warning)")} />
                <span className="min-w-0"><span className="block text-sm font-medium">{h.title}</span><span className="block text-xs text-muted">{h.detail}</span></span></Link></li>;
            })}</ul>)}
        </Panel>
      </div>
      <Panel title="Tax accounts" description="Where each kind of tax posts. The default account is created on first use; map another account of the same type if your chart uses one." flush>
        {accounts.isError ? <LoadError error={accounts.error} onRetry={() => accounts.refetch()} compact /> : !accounts.data ? <div className="p-4"><Skeleton className="h-40" /></div> : (
          <TableWrap className={`rounded-none border-0 ${TAX_TABLE}`}>
            <table>
              <thead><tr><th>Purpose</th><th>Account type</th><th>Account used</th><th>Status</th></tr></thead>
              <tbody>{accounts.data.map((a) => (
                <tr key={a.purpose}><td className="font-medium">{a.label}</td><td>{a.account_type}</td>
                  <td>{canEdit ? (
                    <Select aria-label={`Account for ${a.label}`} value={a.mapped ? a.account_id ?? "" : ""} disabled={mapAccount.isPending}
                      onChange={(e) => void runAction(() => mapAccount.mutateAsync({ purpose: a.purpose, account_id: e.target.value || null }), "Account mapping saved")}>
                      <option value="">Default · {a.default_code}{a.mapped ? "" : ` ${a.account_name}`}</option>
                      {chartRows.filter((c) => c.type === a.account_type && c.is_active).map((c) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}
                    </Select>) : <span>{a.account_code} · {a.account_name}</span>}</td>
                  <td>{a.problem ? <span className="text-xs font-medium text-(--error)">{a.problem}</span> : <span className="text-xs text-(--success)">Ready</span>}</td></tr>))}</tbody>
            </table>
          </TableWrap>)}
      </Panel>
    </>
  );
}
