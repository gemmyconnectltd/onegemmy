"use client";
import { useState } from "react";
import { AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Textarea } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { useReleaseReservations, useReservations } from "@/lib/api/hooks";
import { toast } from "@/lib/feedback";
import { errorText, qty, useMfgFlags } from "@/components/manufacturing/workflow";

/** Materials held by approved work orders, against what is on hand. With "Hold reserved materials" on, nothing else can take them. */
export default function ReservationsPage() {
  const { on } = useMfgFlags();
  const { hasPermission } = useAuth();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const q = useReservations(page, pageSize);
  const release = useReleaseReservations();
  const [releasing, setReleasing] = useState<{ id: string; number: string } | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const rows = q.data?.items ?? [];

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!releasing) return;
    setError(null);
    release.mutate({ orderId: releasing.id, reason }, {
      onSuccess: () => { toast(`${releasing.number}: reserved materials released`, "success"); setReleasing(null); },
      onError: (err) => setError(errorText(err, "Couldn't release the reservation")),
    });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="pesaa-page-title text-foreground">Reserved materials</h1>
        <p className="mt-0.5 text-sm text-muted">
          {on("reservations_binding")
            ? "Held for approved work orders: sales, transfers and adjustments can't take them."
            : "Held for approved work orders. Only other work orders respect them; switch on “Hold reserved materials” to protect them from sales and transfers too."}
        </p>
      </div>
      <div className="overflow-hidden rounded-xl border border-border bg-card">
        {q.isLoading || (q.isError && !q.data) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : rows.length === 0 ? (
          <TableState empty title="Nothing reserved" hint="Approving a work order reserves its materials." />
        ) : (
          <TableScroll label="Reserved materials"><table className="w-full min-w-[760px]">
            <thead><tr className="text-left">
              <th className="px-4 py-3">Material</th><th className="px-4 py-3 text-right">On hand</th><th className="px-4 py-3 text-right">Reserved</th>
              <th className="px-4 py-3 text-right">Free</th><th className="px-4 py-3">Work orders</th>
            </tr></thead>
            <tbody className="divide-y divide-border">
              {rows.map((m) => (
                <tr key={m.product_id}>
                  <td className="px-4 py-3 text-sm font-medium">{m.name}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(m.on_hand)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(m.reserved)}</td>
                  <td className={`px-4 py-3 text-right text-sm font-semibold tabular-nums ${m.short ? "text-red-600" : ""}`}>{qty(m.free)}</td>
                  <td className="px-4 py-3 text-sm">
                    <ul className="space-y-1">
                      {m.reservations.map((r) => (
                        <li key={r.id} className="flex flex-wrap items-center gap-2">
                          <span className="font-mono">{r.order_number}</span><span className="text-muted">{qty(r.quantity)}</span>
                          {r.expires_at && <span className="text-xs text-muted">until {new Date(r.expires_at).toLocaleString()}</span>}
                          {hasPermission("work_orders:approve") && (
                            <Button size="sm" variant="ghost" onClick={() => { setReason(""); setError(null); setReleasing({ id: r.production_order_id, number: r.order_number }); }}>
                              Release
                            </Button>
                          )}
                        </li>
                      ))}
                    </ul>
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
        <Pagination page={page} pageSize={pageSize} total={q.data?.total ?? 0} onPageChange={setPage}
          onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="materials" className="border-t border-border" />
      </div>

      <Drawer open={!!releasing} onClose={() => setReleasing(null)} side="center" size="md" title={releasing ? `Release ${releasing.number}'s materials` : "Release"}
        description="The work order stays approved but no longer holds its materials; it will need them again to complete.">
        <form onSubmit={submit} className="space-y-4 p-5">
          <Field label="Reason" required><Textarea rows={3} required value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          {error && <p role="alert" className="flex items-center gap-2 text-sm text-red-600"><AlertCircle size={14} aria-hidden /> {error}</p>}
          <FormFooter submitLabel="Release" busy={release.isPending} busyLabel="Releasing…" onCancel={() => setReleasing(null)} disabled={!reason.trim()} />
        </form>
      </Drawer>
    </div>
  );
}
