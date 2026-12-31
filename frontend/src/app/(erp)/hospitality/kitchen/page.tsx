"use client";

import { useState } from "react";
import { CheckCheck, Clock, Undo2 } from "lucide-react";
import { Badge, HospitalityHeader, elapsed } from "@/components/hospitality/shared";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Form";
import { FormErrorSummary } from "@/components/ui/FormKit";
import { TableState } from "@/components/ui/TableState";
import { hospitalityApi, useHospitalityRefresh, useKitchen, type ItemStatus, type Ticket } from "@/lib/api/hospitality";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

type Kind = "" | "kitchen" | "bar";
const NEXT: Partial<Record<ItemStatus, "preparing" | "ready">> = { sent: "preparing", preparing: "ready" };

/** The kitchen and bar screen: tickets oldest first, tap an item to move it on (sent → preparing → ready). Refreshes every few seconds. */
export default function KitchenPage() {
  const [kind, setKind] = useState<Kind>("");
  const [station, setStation] = useState("");
  const kitchen = useKitchen({ kind: kind || undefined, station_id: station || undefined });
  const refresh = useHospitalityRefresh();
  const move = useSubmit(({ ids, status }: { ids: string[]; status: "sent" | "preparing" | "ready" }) => hospitalityApi.setStatus(ids, status), {
    onSuccess: () => refresh(),
  });
  const tickets = kitchen.data?.tickets ?? [];
  const stations = (kitchen.data?.stations ?? []).filter((s) => !kind || s.kind === kind);
  const waiting = tickets.filter((t) => !t.all_ready);
  const ready = tickets.filter((t) => t.all_ready);
  return (
    <>
      <HospitalityHeader title="Kitchen & bar" description="New orders appear here by themselves. Tap an item when you start it and again when it is ready.">
        <div role="group" aria-label="Show" className="inline-flex rounded-lg border border-border p-0.5">
          {([["", "Everything"], ["kitchen", "Kitchen"], ["bar", "Bar"]] as const).map(([k, label]) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => { setKind(k); setStation(""); }}
              className={cn("min-h-9 rounded-md px-4 text-[13px] font-semibold", kind === k ? "bg-[var(--primary)] text-white" : "text-muted hover:text-foreground")}>{label}</button>
          ))}
        </div>
        {stations.length > 1 && (
          <Select aria-label="Station" className="w-auto" value={station} onChange={(e) => setStation(e.target.value)}>
            <option value="">Every station</option>
            {stations.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        )}
      </HospitalityHeader>
      <FormErrorSummary error={move.error} />
      <TableState loading={kitchen.isLoading} error={kitchen.error} onRetry={() => void kitchen.refetch()} empty={!kitchen.isLoading && tickets.length === 0}
        title="Nothing to prepare" hint={(kitchen.data?.stations.length ?? 0) === 0 ? "Add your kitchen and bar stations in Setup so orders reach them." : "New orders will show here."} />
      {tickets.length > 0 && (
        <div className="space-y-6">
          {waiting.length > 0
            ? <TicketGrid tickets={waiting} busy={move.busy} onMove={(ids, status) => void move.submit({ ids, status })} />
            : <p className="rounded-xl border border-dashed border-border px-4 py-5 text-center text-[13px] text-muted">Nothing waiting to be prepared.</p>}
          {ready.length > 0 && (
            <section aria-labelledby="ready-heading">
              <h2 id="ready-heading" className="mb-2 text-[14px] font-bold">Ready to serve ({ready.length})</h2>
              <TicketGrid tickets={ready} busy={move.busy} onMove={(ids, status) => void move.submit({ ids, status })} />
            </section>
          )}
        </div>
      )}
    </>
  );
}

function TicketGrid({ tickets, busy, onMove }: { tickets: Ticket[]; busy: boolean; onMove: (ids: string[], status: "sent" | "preparing" | "ready") => void }) {
  return (
    <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
      {tickets.map((t) => {
        const active = t.items.filter((i) => i.status !== "cancelled");
        const left = active.filter((i) => i.status !== "ready");
        return (
          <li key={`${t.order_id}-${t.station_id}`} className={cn("flex flex-col rounded-xl border-2 bg-card",
            t.late ? "border-red-400" : t.all_ready ? "border-[var(--primary)]" : "border-border")}>
            <header className="flex items-start justify-between gap-2 border-b border-border px-3 py-2">
              <div>
                <p className="text-[16px] font-extrabold tracking-tight">{t.table ? `Table ${t.table}` : t.name || t.channel_label} <span className="text-muted">#{t.number}</span></p>
                <p className="text-[12px] text-muted">{t.station} · {t.channel_label}</p>
              </div>
              <span className={cn("inline-flex items-center gap-1 text-[13px] font-bold", t.late && "text-red-600")}><Clock size={13} aria-hidden />{elapsed(t.minutes)}</span>
            </header>
            <ul className="flex-1 divide-y divide-border">
              {t.items.map((i) => {
                const next = NEXT[i.status];
                const cancelled = i.status === "cancelled";
                return (
                  <li key={i.id}>
                    <button type="button" disabled={busy || cancelled || (!next && i.status !== "ready")}
                      onClick={() => (next ? onMove([i.id], next) : onMove([i.id], "preparing"))}
                      aria-label={cancelled ? `${i.name} cancelled` : next ? `${i.name}: mark ${next}` : `${i.name}: back to preparing`}
                      className={cn("flex w-full items-start gap-2 px-3 py-2.5 text-left transition-colors hover:bg-surface disabled:cursor-default disabled:hover:bg-transparent",
                        i.status === "preparing" && "bg-amber-50 dark:bg-amber-500/10", i.status === "ready" && "bg-[var(--primary)]/[0.07]")}>
                      <span className="w-8 text-[15px] font-extrabold">{i.quantity}×</span>
                      <span className="min-w-0 flex-1">
                        <span className={cn("block text-[14px] font-semibold", cancelled && "line-through")}>{i.name}{i.size_name ? ` · ${i.size_name}` : ""}</span>
                        {i.modifiers.length > 0 && <span className="block text-[12.5px]">{i.modifiers.join(", ")}</span>}
                        {i.notes && <span className="block text-[12.5px] font-semibold text-amber-700 dark:text-amber-400">{i.notes}</span>}
                        {cancelled && <span className="block text-[12px] text-red-600">Cancelled{i.cancel_reason ? `: ${i.cancel_reason}` : ""}</span>}
                      </span>
                      {!cancelled && <Badge tone={i.status === "ready" ? "success" : i.status === "preparing" ? "warning" : "neutral"}>
                        {i.status === "sent" ? "New" : i.status === "preparing" ? "Preparing" : "Ready"}</Badge>}
                      {i.status === "ready" && <Undo2 size={13} className="mt-1 text-muted" aria-hidden />}
                    </button>
                  </li>
                );
              })}
            </ul>
            {left.length > 0 && (
              <footer className="border-t border-border p-2">
                <Button className="w-full" disabled={busy} onClick={() => onMove(left.map((i) => i.id), "ready")}><CheckCheck aria-hidden />All ready</Button>
              </footer>
            )}
          </li>
        );
      })}
    </ul>
  );
}
