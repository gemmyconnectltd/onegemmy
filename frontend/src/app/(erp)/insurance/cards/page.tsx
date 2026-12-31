"use client";

import { useState } from "react";
import { Pencil, Plus, Search } from "lucide-react";
import { CardForm } from "@/components/insurance/CardForm";
import { Badge, InsuranceHeader, RELATIONSHIPS, day, percent } from "@/components/insurance/shared";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { useInsuranceCards, useInsurers, type InsuranceCard } from "@/lib/api/insurance";
import { useDebouncedValue } from "@/lib/useDebouncedValue";

/** Patients' insurance cards: the member number and share the till uses to bill the insurer. */
export default function CardsPage() {
  const { hasPermission } = useAuth();
  const canAdd = hasPermission("insurance:create");
  const canEdit = hasPermission("insurance:update");
  const [q, setQ] = useState("");
  const [provider, setProvider] = useState("");
  const search = useDebouncedValue(q);
  const cards = useInsuranceCards({ q: search || undefined, provider_id: provider || undefined });
  const insurers = useInsurers();
  const [editing, setEditing] = useState<InsuranceCard | "new" | null>(null);
  const rows = cards.data ?? [];
  const filtered = !!(search || provider);
  const relation = (r: string) => RELATIONSHIPS.find(([k]) => k === r)?.[1] ?? r;
  return (
    <>
      <InsuranceHeader title="Patients' cards" description="Each patient's insurer, member number and the share the insurer pays.">
        {canAdd && <Button onClick={() => setEditing("new")}><Plus aria-hidden />Add a card</Button>}
      </InsuranceHeader>
      <div className="mb-4 grid gap-3 sm:grid-cols-[minmax(0,20rem)_minmax(0,14rem)]">
        <Field label="Search">
          <div className="relative"><Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
            <Input className="pl-8" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Patient, member number or holder" maxLength={100} /></div>
        </Field>
        <Field label="Insurer">
          <Select value={provider} onChange={(e) => setProvider(e.target.value)}>
            <option value="">All insurers</option>
            {(insurers.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
      </div>
      <TableState loading={cards.isLoading} error={cards.error} onRetry={() => void cards.refetch()} empty={!cards.isLoading && rows.length === 0}
        filtered={filtered} onClearFilters={() => { setQ(""); setProvider(""); }}
        title="No insurance cards yet" hint="Add a patient's card here or at the till, then the insurer's share is billed at checkout." />
      {rows.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr className="text-left"><th>Patient</th><th>Insurer</th><th>Member number</th><th>Member</th><th className="text-right">Insurer pays</th><th>Expires</th><th>Status</th>
              {canEdit && <th className="text-right"><span className="sr-only">Actions</span></th>}</tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id}>
                  <td className="font-medium">{c.customer_name ?? "—"}</td>
                  <td>{c.provider_name}{c.plan_name && <span className="block text-xs text-muted">{c.plan_name}</span>}</td>
                  <td className="font-mono text-xs">{c.member_number}</td>
                  <td>{relation(c.relationship_to_holder)}{c.holder_name && c.relationship_to_holder !== "self" && <span className="block text-xs text-muted">of {c.holder_name}</span>}</td>
                  <td className="text-right tabular-nums">{percent(c.effective_coverage_percent)}</td>
                  <td className="whitespace-nowrap">{day(c.expires_on)}</td>
                  <td>{!c.is_active ? <Badge tone="neutral">Switched off</Badge> : c.expired ? <Badge tone="error">Expired</Badge> : c.unusable_reason ? <span className="pesaa-badge pesaa-badge-warning whitespace-normal">{c.unusable_reason}</span> : <Badge tone="success">Valid</Badge>}</td>
                  {canEdit && <td className="text-right"><Button size="sm" variant="ghost" aria-label={`Edit the card of ${c.customer_name ?? c.member_number}`} onClick={() => setEditing(c)}><Pencil size={14} aria-hidden /></Button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
      {editing && <CardForm card={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}
