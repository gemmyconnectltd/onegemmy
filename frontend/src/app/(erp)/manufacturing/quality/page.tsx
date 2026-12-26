"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import { SelfApprovedBadge } from "@/components/manufacturing/BatchStatusBadge";
import { useState } from "react";
import { AlertCircle, CheckCircle2, ClipboardCheck, PauseCircle, ShieldCheck, XCircle } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { Drawer } from "@/components/ui/Drawer";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { useAppConfig } from "@/lib/appConfig";
import { useBatchAction, useCreateReworkOrder, useQualityBatch, useQualityBatches, useRecordQualityCheck } from "@/lib/api/hooks";
import { useMfgFlags } from "@/components/manufacturing/workflow";
import { useAuth } from "@/lib/auth";
import { toast } from "@/lib/feedback";
import type { ApiBatch } from "@/lib/api/manufacturing";

// Only released quantity is available stock. Everything else waits here for a quality decision.
const STATUSES = ["pending_inspection", "quarantined", "rework", "released", "rejected"];
const LABEL: Record<string, string> = {
  pending_inspection: "Pending inspection", quarantined: "On hold", rework: "Rework", released: "Released", rejected: "Rejected",
};
const BADGE: Record<string, string> = {
  pending_inspection: "bg-amber-100 text-amber-700", quarantined: "bg-red-100 text-red-600", rework: "bg-blue-100 text-blue-700",
  released: "bg-emerald-100 text-emerald-700", rejected: "bg-surface text-muted border border-border",
};
const EMPTY_CHECK = { name: "", method: "", result_value: "", unit: "", acceptable_range: "", sample_id: "", attachment_url: "", result: "pending", required: true, due_at: "" };
const n = (v: string | number | null | undefined) => Number(v ?? 0).toLocaleString();

function detail(err: unknown, fallback: string) {
  return apiErrorMessage(err, fallback);
}

export default function QualityPage() {
  const { brandColor: COLOR } = useAppConfig();
  const [filter, setFilter] = useState<string>("pending_inspection");
  const [openId, setOpenId] = useState<string | null>(null);
  const [check, setCheck] = useState(EMPTY_CHECK);
  const [reason, setReason] = useState("");
  const [qty, setQty] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);

  const listQ = useQualityBatches(1, 200, filter === "all" ? undefined : filter);
  const allQ = useQualityBatches(1, 500);
  const batchQ = useQualityBatch(openId);
  const recordCheck = useRecordQualityCheck();
  const batchAction = useBatchAction();
  const createRework = useCreateReworkOrder();
  const { on } = useMfgFlags();
  const { hasPermission } = useAuth();
  const batches = listQ.data?.items ?? [];
  const all = allQ.data?.items ?? [];
  const count = (s: string) => all.filter((b) => b.status === s).length;

  const open = (b: ApiBatch) => {
    recordCheck.reset();
    batchAction.reset();
    setActionError(null);
    setCheck(EMPTY_CHECK);
    setReason("");
    setQty("");
    setOpenId(b.id);
  };

  const submitCheck = (e: React.FormEvent) => {
    e.preventDefault();
    if (!openId || !check.name.trim()) return;
    setActionError(null);
    const data = Object.fromEntries(Object.entries(check).map(([k, v]) => [k, v === "" ? null : v]));
    recordCheck.mutate({ id: openId, data }, {
      onSuccess: () => setCheck(EMPTY_CHECK),
      onError: (err) => setActionError(detail(err, "Couldn't record the check")),
    });
  };

  const act = (action: "release" | "hold" | "reject" | "rework") => {
    if (!openId) return;
    setActionError(null);
    if (action !== "release" && reason.trim().length < 3) {
      setActionError("Give the reason for this decision.");
      return;
    }
    const data = action === "release" ? { quantity: qty ? Number(qty) : null, reason: reason.trim() || null } : { reason: reason.trim() };
    batchAction.mutate({ id: openId, action, data }, {
      onSuccess: () => { setReason(""); setQty(""); },
      onError: (err) => setActionError(detail(err, "Couldn't save the decision")),
    });
  };

  // A rework order (businesses with "Rework orders" on): the batch's rework becomes a work order with its own materials and costs.
  const reworkOrder = () => {
    if (!openId) return;
    setActionError(null);
    if (reason.trim().length < 3) { setActionError("Say what the rework is for."); return; }
    createRework.mutate({ batchId: openId, data: { reason: reason.trim(), items: [] } }, {
      onSuccess: (r) => { setReason(""); toast(`Rework order ${r.data.order_number} created: submit it from Work orders`, "success"); },
      onError: (err) => setActionError(detail(err, "Couldn't create the rework order")),
    });
  };

  const d = batchQ.data;
  const b = d?.batch;
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">Quality</h1>
          <p className="text-sm text-muted mt-0.5">Production and returned batches wait here until quality releases them. Only released stock can be sold.</p>
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard label="Pending inspection" value={count("pending_inspection")} icon={ClipboardCheck} color="#b45309" />
        <StatCard label="On hold" value={count("quarantined")} icon={PauseCircle} color="#dc2626" />
        <StatCard label="Rework" value={count("rework")} icon={AlertCircle} color="#0284c7" />
        <StatCard label="Released" value={count("released")} icon={CheckCircle2} color={COLOR} />
      </div>

      <div className="flex items-center gap-1 bg-surface border border-border rounded-xl p-1 w-fit flex-wrap">
        {[...STATUSES, "all"].map((t) => (
          <button key={t} onClick={() => setFilter(t)}
            className={`px-3 py-1.5 text-[12px] font-semibold rounded-lg transition-colors ${filter === t ? "text-white" : "text-foreground/50 hover:text-foreground"}`}
            style={filter === t ? { backgroundColor: COLOR } : undefined}>
            {t === "all" ? "All" : LABEL[t]}
          </button>
        ))}
      </div>

      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {listQ.isLoading || (listQ.isError && !listQ.data) ? (
          <TableState loading={listQ.isLoading} error={listQ.isError ? listQ.error : undefined} onRetry={() => void listQ.refetch()} />
        ) : batches.length === 0 ? (
          <div className="py-20 text-center">
            <ShieldCheck size={32} className="text-border mx-auto mb-3" />
            <p className="text-sm font-semibold text-muted">No batches here</p>
            <p className="text-xs text-muted mt-1">Completing a work order for a batch-tracked SKU creates a batch pending inspection.</p>
          </div>
        ) : (
          <TableScroll mobileLayout="cards"><table className="w-full min-w-[720px]">
            <thead>
              <tr className="border-b border-border text-left">
                {["Batch", "Product", "Source", "Made", "On hold", "Available", "Rejected", "Status"].map((h) => (
                  <th key={h} className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {batches.map((row) => (
                <tr key={row.id} className="hover:bg-surface/50 transition-colors cursor-pointer" onClick={() => open(row)}>
                  <td className="px-4 py-3 text-sm font-bold text-foreground font-mono">{row.batch_number}</td>
                  <td className="px-4 py-3 text-sm text-foreground">{row.product_name ?? "—"}</td>
                  <td className="px-4 py-3 text-sm text-muted capitalize">{row.source}</td>
                  <td className="px-4 py-3 text-sm text-muted">{row.manufactured_date ?? "—"}</td>
                  <td className="px-4 py-3 text-sm tabular-nums">{n(row.qty_on_hold)}</td>
                  <td className="px-4 py-3 text-sm tabular-nums">{n(row.quantity_remaining)}</td>
                  <td className="px-4 py-3 text-sm tabular-nums">{n(row.qty_rejected)}</td>
                  <td className="px-4 py-3">
                    <span className={`inline-block text-[11px] font-semibold px-2.5 py-1 rounded-full ${BADGE[row.status] ?? ""}`}>{LABEL[row.status] ?? row.status}</span>
                    {row.self_approved && <span className="ml-1"><SelfApprovedBadge show /></span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div></div>

      <Drawer open={!!openId} onClose={() => setOpenId(null)} side="center" size="wide"
        title={b ? `Batch ${b.batch_number}` : "Batch"} description={b ? `${b.product_name ?? ""} · ${LABEL[b.status] ?? b.status}` : undefined}>
        {!d || !b ? (
          <div className="p-5"><TableState loading={batchQ.isLoading} error={batchQ.isError ? batchQ.error : undefined} onRetry={() => void batchQ.refetch()} /></div>
        ) : (
          <div className="p-5 space-y-6">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <StatCard label="Produced / returned" value={n(b.quantity)} icon={ClipboardCheck} color={COLOR} />
              <StatCard label="On hold" value={n(b.qty_on_hold)} icon={PauseCircle} color="#dc2626" />
              <StatCard label="Available" value={n(b.quantity_remaining)} icon={CheckCircle2} color="#10b981" />
              <StatCard label="Rejected" value={n(b.qty_rejected)} icon={XCircle} color="#6b7280" />
            </div>
            {d.release_blocker && b.status !== "released" && b.status !== "rejected" && (
              <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">{d.release_blocker}</p>
            )}

            <section>
              <h2 className="text-sm font-semibold text-foreground mb-2">Quality checks</h2>
              {d.checks.length === 0 ? <p className="text-xs text-muted">No checks recorded yet.</p> : (
                <TableScroll><table className="w-full min-w-[640px]">
                  <thead><tr className="border-b border-border text-left">
                    {["Check", "Method", "Result", "Acceptable", "Sample", "Outcome"].map((h) => (
                      <th key={h} className="px-3 py-2 text-[11px] font-semibold text-muted uppercase tracking-wide">{h}</th>
                    ))}
                  </tr></thead>
                  <tbody className="divide-y divide-border">
                    {d.checks.map((c) => (
                      <tr key={c.id}>
                        <td className="px-3 py-2 text-sm">{c.name}{c.required ? "" : " (optional)"}</td>
                        <td className="px-3 py-2 text-sm text-muted">{c.method ?? "—"}</td>
                        <td className="px-3 py-2 text-sm">{c.result_value ?? "—"} {c.unit ?? ""}</td>
                        <td className="px-3 py-2 text-sm text-muted">{c.acceptable_range ?? "—"}</td>
                        <td className="px-3 py-2 text-sm text-muted">{c.sample_id ?? "—"}</td>
                        <td className="px-3 py-2 text-sm font-semibold capitalize">{c.result}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></TableScroll>
              )}
              {b.status !== "rejected" && (
                <form onSubmit={submitCheck} className="mt-3 grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <Field label="Check / test" required><Input value={check.name} maxLength={150} onChange={(e) => setCheck((c) => ({ ...c, name: e.target.value }))} /></Field>
                  <Field label="Method / reference"><Input value={check.method} onChange={(e) => setCheck((c) => ({ ...c, method: e.target.value }))} /></Field>
                  <Field label="Result value"><Input value={check.result_value} onChange={(e) => setCheck((c) => ({ ...c, result_value: e.target.value }))} /></Field>
                  <Field label="Unit"><Input value={check.unit} onChange={(e) => setCheck((c) => ({ ...c, unit: e.target.value }))} /></Field>
                  <Field label="Acceptable range / reference"><Input value={check.acceptable_range} onChange={(e) => setCheck((c) => ({ ...c, acceptable_range: e.target.value }))} /></Field>
                  <Field label="Sample ID"><Input value={check.sample_id} onChange={(e) => setCheck((c) => ({ ...c, sample_id: e.target.value }))} /></Field>
                  <Field label="Attachment link"><Input value={check.attachment_url} onChange={(e) => setCheck((c) => ({ ...c, attachment_url: e.target.value }))} /></Field>
                  <Field label="Due by (for pending checks)"><Input type="datetime-local" value={check.due_at} onChange={(e) => setCheck((c) => ({ ...c, due_at: e.target.value }))} /></Field>
                  <Field label="Outcome">
                    <Select value={check.result} onChange={(e) => setCheck((c) => ({ ...c, result: e.target.value }))}>
                      <option value="pending">Pending</option><option value="pass">Pass</option><option value="fail">Fail</option>
                    </Select>
                  </Field>
                  <label className="flex items-center gap-2 text-sm text-foreground">
                    <input type="checkbox" className="w-4 h-4 rounded" checked={check.required} onChange={(e) => setCheck((c) => ({ ...c, required: e.target.checked }))} />
                    Required for release
                  </label>
                  <div className="sm:col-span-2 flex justify-end items-end">
                    <Button type="submit" variant="secondary" disabled={recordCheck.isPending || !check.name.trim()}>Record check</Button>
                  </div>
                </form>
              )}
            </section>

            {b.status !== "rejected" && (
              <section className="space-y-3">
                <h2 className="text-sm font-semibold text-foreground">Decision</h2>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <Field label="Quantity to release (blank = all on hold)">
                    <Input type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
                  </Field>
                  <div className="sm:col-span-2">
                    <Field label="Reason (required to hold, reject or rework)">
                      <Textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
                    </Field>
                  </div>
                </div>
                {actionError && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{actionError}</p>}
                <div className="flex flex-wrap gap-2 justify-end">
                  {b.status !== "released" && <Button color={COLOR} disabled={batchAction.isPending} onClick={() => act("release")}>Release</Button>}
                  {b.status !== "quarantined" && <Button variant="secondary" disabled={batchAction.isPending} onClick={() => act("hold")}>Quarantine / hold</Button>}
                  {b.status !== "rework" && <Button variant="secondary" disabled={batchAction.isPending} onClick={() => act("rework")}>Rework</Button>}
                  {b.status === "rework" && on("rework_orders") && hasPermission("work_orders:create") && (
                    <Button variant="secondary" disabled={createRework.isPending} onClick={reworkOrder}>Create rework order</Button>
                  )}
                  <Button variant="destructive" disabled={batchAction.isPending} onClick={() => act("reject")}>Reject</Button>
                </div>
                <p className="text-[11px] text-muted">Releasing needs the quality release permission and can&apos;t be done by the person who completed the work order.</p>
              </section>
            )}

            <section>
              <h2 className="text-sm font-semibold text-foreground mb-2">History</h2>
              <ul className="space-y-1.5">
                {d.events.map((e) => (
                  <li key={e.id} className="text-xs text-muted">
                    <span className="text-foreground font-semibold capitalize">{e.kind.replace("_", " ")}</span> {n(e.quantity)} ·
                    available {n(e.available_before)} → {n(e.available_after)} · on hold {n(e.hold_before)} → {n(e.hold_after)}
                    {e.reason ? ` · ${e.reason}` : ""} · {new Date(e.created_at).toLocaleString()}
                  </li>
                ))}
              </ul>
            </section>
          </div>
        )}
      </Drawer>
    </div>
  );
}
