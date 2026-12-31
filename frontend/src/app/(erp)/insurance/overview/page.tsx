"use client";

import Link from "next/link";
import { Banknote, CircleCheck, Clock, Send } from "lucide-react";
import { InsuranceHeader, money } from "@/components/insurance/shared";
import { LoadError } from "@/components/ui/LoadState";
import { StatCard } from "@/components/ui/StatCard";
import { TableWrap } from "@/components/ui/Table";
import { useInsuranceSummary } from "@/lib/api/insurance";

const count = (n: number | undefined) => `${n ?? 0} claim${n === 1 ? "" : "s"}`;
const SETUP = [
  { key: "insurers", name: "Insurers", what: "Who you bill, and the share each pays by default" },
  { key: "plans", name: "Plans", what: "Optional: covers of one insurer with different shares" },
  { key: "rules", name: "Coverage rules", what: "Another share for a product, a category or everything" },
  { key: "cards", name: "Patients' cards", what: "Added here, with the customer or at the till" },
] as const;

/** Where the insurers' money stands, step by step, and the setup that decides each split. */
export default function InsuranceOverviewPage() {
  const summary = useInsuranceSummary();
  const s = summary.data;
  return (
    <>
      <InsuranceHeader title="Insurance overview" description="Where insurers' money stands, and the setup behind it. Patients without insurance pay 100% and never appear here." />
      {summary.isError && <div className="mb-4"><LoadError error={summary.error} onRetry={() => void summary.refetch()} /></div>}
      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="To send" icon={Send} tone={s?.to_send ? "warning" : "default"} loading={!s} value={s ? money(s.to_send_amount) : "—"} hint={count(s?.to_send)} href="/insurance?view=Pending" />
        <StatCard label="Waiting for an answer" icon={Clock} loading={!s} value={s ? money(s.awaiting_amount) : "—"} hint={count(s?.awaiting)} href="/insurance?view=Submitted" />
        <StatCard label="Approved, to collect" icon={Banknote} loading={!s} value={s ? money(s.to_collect_amount) : "—"} hint={count(s?.to_collect)} href="/insurance?view=to_collect" />
        <StatCard label="Received from insurers" icon={CircleCheck} loading={!s} value={s ? money(s.paid_amount) : "—"} hint={count(s?.paid)} href="/insurance?view=Paid" />
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <section aria-label="Owed by each insurer">
          <h2 className="pesaa-section-title mb-2">Who owes the most</h2>
          {s?.owed_by.length ? (
            <TableWrap><table><thead><tr className="text-left"><th>Insurer</th><th className="text-right">Open claims</th><th className="text-right">Owed to you</th></tr></thead>
              <tbody>{s.owed_by.map((r) => <tr key={r.provider_id}><td><Link className="font-medium text-primary hover:underline" href={`/insurance?provider=${r.provider_id}`}>{r.provider_name}</Link></td>
                <td className="text-right tabular-nums">{r.claims}</td><td className="text-right font-medium tabular-nums">{money(r.amount)}</td></tr>)}</tbody></table></TableWrap>
          ) : <p className="rounded-xl border border-dashed border-border px-3 py-6 text-center text-sm text-muted">{s ? "No insurer owes you anything." : "Loading…"}</p>}
        </section>
        <section aria-label="Insurance setup">
          <h2 className="pesaa-section-title mb-2">Setup</h2>
          <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card">
            {SETUP.map((r) => <li key={r.key}><Link href={`/insurance/${r.key}`} className="flex items-center justify-between gap-3 px-4 py-3 text-sm hover:bg-surface">
              <span className="min-w-0"><span className="block font-medium">{r.name}</span><span className="block text-xs text-muted">{r.what}</span></span>
              <span className="shrink-0 text-right tabular-nums"><span className="font-semibold">{s ? s.setup[r.key].active : "—"}</span><span className="block text-xs text-muted">in use of {s ? s.setup[r.key].total : "—"}</span></span>
            </Link></li>)}
          </ul>
        </section>
      </div>
    </>
  );
}
