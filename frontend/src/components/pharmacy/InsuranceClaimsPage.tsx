"use client";

import { useState } from "react";
import { Search, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { ExportButton } from "@/components/ui/ExportButton";
import { Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useAppConfig } from "@/lib/appConfig";
import { pharmacyApi } from "@/lib/api";
import { usePharmacyInsuranceClaims } from "@/lib/api/hooks";
import { fmtDate } from "@/lib/date";
import { fetchEvery } from "@/lib/exportTable";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { InsuranceClaimDrawer } from "./InsuranceClaimDrawer";
import { CLAIM_STATUS, ClaimStatusBadge, moneyLabel } from "./InsuranceShared";
import { ProviderPicker } from "./Pickers";

export function InsuranceClaimsPage({ initialStatus = "", initialProvider = null }: { initialStatus?: string; initialProvider?: { id: string; label: string } | null }) {
  const { currency } = useAppConfig();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState(initialStatus === "to_collect" || initialStatus in CLAIM_STATUS ? initialStatus : "");
  const [provider, setProvider] = useState(initialProvider);
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const [openId, setOpenId] = useState<string | null>(null);
  const range = periodRange(period);
  const filters = { search: useDebouncedValue(search.trim(), 300) || undefined, status: status || undefined, provider_id: provider?.id, date_from: range.from, date_to: range.to };
  const query = usePharmacyInsuranceClaims(page, filters);
  const items = query.data?.items ?? [];
  const filtered = !!(search || status || provider || range.from || range.to);
  const refilter = (change: () => void) => { change(); setPage(1); };
  const clear = () => refilter(() => { setSearch(""); setStatus(""); setProvider(null); setPeriod(ALL_TIME); });

  const build = async () => {
    const all = await fetchEvery((p, size) => pharmacyApi.claims(p, filters, size));
    return { filename: "insurance-claims", headers: ["Claim", "Sale", "Sale date", "Insurer", "Plan", "Card number", "Patient", "Sale total", "Claimed", "Insurer covers", "Returned", "Patient pays", "Status", "Received", "Received on", "Reference", "Reason"],
      rows: all.map((c) => [c.claim_number, c.order_number, c.sold_at ? fmtDate(c.sold_at) : "", c.provider_name, c.plan_name, c.member_number, c.patient_name, Number(c.gross_amount), Number(c.insurer_amount), Number(c.share),
        Number(c.returned_amount), Number(c.patient_amount), CLAIM_STATUS[c.status], c.paid_amount == null ? "" : Number(c.paid_amount), c.paid_on ?? "", c.payment_reference ?? "", c.rejection_reason ?? ""]) };
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div><h1 className="pesaa-page-title">Insurance claims</h1><p className="mt-0.5 text-sm text-muted">One claim per insured sale: send it, record the insurer&apos;s answer, then its payment.</p></div>
        <ExportButton build={build} disabled={!query.data?.total} />
      </header>
      <div className="pesaa-responsive-toolbar flex flex-wrap items-end gap-3">
        <div className="relative min-w-[220px] flex-1"><Search size={16} className="pointer-events-none absolute left-3 top-3 text-muted" aria-hidden /><Input aria-label="Search insurance claims" className="pl-9" placeholder="Claim, patient, card or sale number" value={search} onChange={(e) => refilter(() => setSearch(e.target.value))} /></div>
        <Select aria-label="Claim status" className="w-48" value={status} onChange={(e) => refilter(() => setStatus(e.target.value))}>
          <option value="">All claims</option><option value="to_collect">Accepted, to collect</option>
          {Object.entries(CLAIM_STATUS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </Select>
        <div className="flex items-center gap-1">
          <ProviderPicker label="Filter by insurer" className="w-52" value={provider?.id ?? ""} selectedLabel={provider?.label ?? ""} placeholder="All insurers" onPick={(id, label) => refilter(() => setProvider({ id, label }))} />
          {provider && <Button size="sm" variant="ghost" aria-label="Show every insurer" onClick={() => refilter(() => setProvider(null))}><X size={14} aria-hidden /></Button>}
        </div>
        <PeriodFilter label="Sale date" value={period} onChange={(value) => refilter(() => setPeriod(value))} align="end" />
      </div>
      <TableState loading={query.isLoading} error={query.isError && !query.data ? query.error : undefined} onRetry={() => void query.refetch()} empty={!!query.data && !items.length} filtered={filtered} onClearFilters={clear}
        title="No insurance claims yet" hint="A claim is made when a sale is completed with a customer's insurance card. Sales without insurance make none." />
      {items.length > 0 && <section className="overflow-hidden rounded-xl border border-border bg-card">
        <TableScroll label="Insurance claims"><table className="w-full min-w-[980px] text-left text-sm">
          <thead className="border-b border-border bg-surface text-xs font-semibold text-muted"><tr><th className="px-4 py-3">Claim</th><th className="px-4 py-3">Sale</th><th className="px-4 py-3">Patient</th><th className="px-4 py-3">Insurer</th><th className="px-4 py-3 text-right">Sale total</th><th className="px-4 py-3 text-right">Insurer covers</th><th className="px-4 py-3">Status</th><th className="px-4 py-3 text-right">Action</th></tr></thead>
          <tbody className="divide-y divide-border">{items.map((claim) => <tr key={claim.id} className="hover:bg-surface">
            <td className="px-4 py-3 font-mono text-xs font-medium">{claim.claim_number}</td>
            <td className="px-4 py-3"><p className="font-mono text-xs">{claim.order_number}</p><p className="text-xs text-muted">{claim.sold_at ? fmtDate(claim.sold_at) : "—"}</p></td>
            <td className="px-4 py-3"><p className="font-medium">{claim.patient_name}</p><p className="font-mono text-xs text-muted">{claim.member_number}</p></td>
            <td className="px-4 py-3"><p>{claim.provider_name}</p><p className="text-xs text-muted">{claim.plan_name}</p></td>
            <td className="px-4 py-3 text-right tabular-nums">{moneyLabel(claim.gross_amount, currency)}</td>
            <td className="px-4 py-3 text-right font-semibold tabular-nums text-accent">{moneyLabel(claim.share, currency)}{Number(claim.share) !== Number(claim.insurer_amount) && <span className="block text-xs font-normal text-muted">of {moneyLabel(claim.insurer_amount, currency)} claimed</span>}</td>
            <td className="px-4 py-3"><ClaimStatusBadge status={claim.status} /></td>
            <td className="px-4 py-3 text-right"><Button size="sm" variant="outline" aria-label={`Open claim ${claim.claim_number}`} onClick={() => setOpenId(claim.id)}>Open</Button></td>
          </tr>)}</tbody>
        </table></TableScroll>
        {query.data && <Pagination page={query.data.page} pageSize={query.data.page_size} total={query.data.total} onPageChange={setPage} itemLabel="claims" />}
      </section>}
      {openId && <InsuranceClaimDrawer id={openId} onClose={() => setOpenId(null)} />}
    </div>
  );
}
