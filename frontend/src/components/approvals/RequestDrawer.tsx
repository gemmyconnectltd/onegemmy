"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { SelfApprovedBadge } from "@/components/manufacturing/BatchStatusBadge";
import Link from "next/link";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Textarea } from "@/components/ui/Form";
import { TableState } from "@/components/ui/TableState";
import { approvalsApi, type RequestRow } from "@/lib/api/approvals";
import { useCancelApproval, useDecideApproval } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";
import { fmtDateTime } from "@/lib/date";
import { toast } from "@/lib/feedback";
import { cn } from "@/lib/utils";

export const STATUS_BADGE: Record<string, [string, string]> = {
  pending: ["Pending", "pesaa-badge-warning"], approved: ["Approved", "pesaa-badge-success"], rejected: ["Rejected", "pesaa-badge-error"], cancelled: ["Withdrawn", "pesaa-badge-neutral"],
  reversed: ["Reversed", "pesaa-badge-neutral"],
};
export const EXEC_BADGE: Record<string, [string, string]> = {
  waiting: ["Waiting to be done", "pesaa-badge-neutral"], executed: ["Completed", "pesaa-badge-success"], failed: ["Not carried out", "pesaa-badge-error"],
};

/** Status and, once approved, whether the operation was actually carried out: approved is never shown as done. */
export function RequestStatus({ status, execution }: { status: string; execution: string | null }) {
  const [label, tone] = STATUS_BADGE[status] ?? [status, "pesaa-badge-neutral"];
  const exec = status === "approved" && execution ? EXEC_BADGE[execution] : null;
  return <span className="inline-flex flex-wrap gap-1"><span className={`pesaa-badge ${tone}`}>{label}</span>{exec && <span className={`pesaa-badge ${exec[1]}`}>{exec[0]}</span>}</span>;
}

/** One request: summary, what it changes, the decision, what was carried out, the timeline from the audit log, and the
 *  actions this person may take (approve, reject with a reason, withdraw their own, retry a failed execution). */
export function RequestDrawer({ row, branchName, onClose }: { row: RequestRow | null; branchName: (id: string | null) => string; onClose: () => void }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const q = useQuery({ queryKey: ["approvals", "detail", row?.source, row?.id], queryFn: () => approvalsApi.detail(row!.source, row!.id).then((r) => r.data), enabled: !!row });
  const decide = useDecideApproval();
  const cancel = useCancelApproval();
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  if (!row) return null;
  const d = q.data?.request;
  const fail = (e: unknown) => toast(apiErrorMessage(e, "That didn't work. Try again."), "error");
  const done = (msg: string) => { toast(msg); void qc.invalidateQueries({ queryKey: ["approvals"] }); onClose(); };
  const act = (approve: boolean) => decide.mutate({ id: row.id, approve, note: note.trim() || undefined }, { onSuccess: () => done(approve ? "Approved" : "Rejected"), onError: fail });
  const retry = async () => {
    setBusy(true);
    try { const r = await approvalsApi.retry(row.id); toast(r.message ?? "Tried again", r.data.execution_status === "executed" ? "success" : "error"); void qc.invalidateQueries({ queryKey: ["approvals"] }); }
    catch (e) { fail(e); } finally { setBusy(false); }
  };
  const dl = (items: [string, React.ReactNode][]) => (
    <dl className="divide-y divide-border rounded-xl border border-border">{items.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => (
      <div key={k} className="flex items-start justify-between gap-3 px-4 py-2.5 text-sm"><dt className="shrink-0 text-muted">{k}</dt><dd className="min-w-0 text-right text-foreground">{v}</dd></div>))}</dl>
  );
  const mine = !!user?.id && row.requested_by_id === user.id && row.status === "pending" && row.source === "approval";

  return (
    <Drawer open={!!row} onClose={onClose} size="wide" title={row.reference ?? row.type} description={`${row.type} · ${row.title}`}
      footer={row.source !== "approval" ? <Link href={row.link} className={cn(buttonVariants({ variant: "default" }), "w-full")}>Open in its module <ArrowRight size={15} /></Link>
        : row.status === "pending" && (row.can_decide || mine) ? (
          <div className="space-y-2">
            {rejecting && <Textarea aria-label="Why it is rejected" rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Say why, so they know what to change" />}
            <div className="flex flex-wrap justify-end gap-2">
              {mine && <Button variant="ghost" loading={cancel.isPending} onClick={() => cancel.mutate(row.id, { onSuccess: () => done("Withdrawn"), onError: fail })}>Withdraw</Button>}
              {row.can_decide && (rejecting
                ? <><Button variant="ghost" onClick={() => setRejecting(false)}>Back</Button><Button variant="destructive" disabled={!note.trim()} loading={decide.isPending} onClick={() => act(false)}>Confirm rejection</Button></>
                : <><Button variant="outline" onClick={() => setRejecting(true)}>Reject</Button><Button loading={decide.isPending} onClick={() => act(true)}>Approve</Button></>)}
            </div>
          </div>) : d?.can_retry ? <Button className="w-full" loading={busy} onClick={() => void retry()}>Try to carry it out again</Button> : null}>
      <div className="space-y-4 p-4 sm:p-5">
        {q.isLoading || q.error || !d ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} /> : <>
          <section className="space-y-2" aria-label="Request">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">Request</h3>
            {dl([["Reference", row.reference ?? "—"], ["Type", row.type], ["Status", <RequestStatus key="s" status={row.status} execution={row.execution} />],
              ["Branch", branchName(row.branch_id)], ["Requested by", row.requested_by ?? "—"], ["Submitted", row.requested_at ? fmtDateTime(row.requested_at) : "—"],
              ["Change", row.impact], ["Reason", d.reason ?? null]])}
          </section>
          {(row.decided_by || row.status !== "pending") && <section className="space-y-2" aria-label="Decision">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">Decision</h3>
            {row.self_approved && <SelfApprovedBadge show />}
            {dl([["Decided by", row.decided_by ?? (row.status === "cancelled" ? "Withdrawn by the requester" : "—")], ["When", row.decided_at ? fmtDateTime(row.decided_at) : null],
              ["Comment", d.decision_note ?? null]])}
          </section>}
          {row.source === "approval" && row.status === "approved" && <section className="space-y-2" aria-label="Execution">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">Carried out</h3>
            {dl([["Result", d.execution_status ? EXEC_BADGE[d.execution_status]?.[0] : "—"], ["When", d.executed_at ? fmtDateTime(d.executed_at) : null],
              ["Record", d.result_ref ?? null], ["Why it failed", d.execution_error ? <span key="e" className="text-(--error)">{d.execution_error}</span> : null]])}
          </section>}
          <section className="space-y-2" aria-label="Timeline">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">Timeline</h3>
            {!q.data!.timeline.length ? <p className="text-sm text-muted">No recorded steps yet.</p> : (
              <ol className="relative space-y-3 pl-5 before:absolute before:bottom-1.5 before:left-[5px] before:top-1.5 before:w-px before:bg-border">
                {q.data!.timeline.map((t, i) => (
                  <li key={i} className="relative">
                    <span className={cn("absolute -left-5 top-1.5 size-2.5 rounded-full ring-4 ring-card", /reject|fail/.test(t.action) ? "bg-(--error)" : /approv|execut/.test(t.action) ? "bg-(--success)" : "bg-muted")} aria-hidden />
                    <p className="text-sm text-foreground">{t.summary}</p>
                    <p className="text-xs text-muted">{t.by ?? "System"} · {fmtDateTime(t.at)}</p>
                  </li>))}
              </ol>)}
          </section>
        </>}
      </div>
    </Drawer>
  );
}
