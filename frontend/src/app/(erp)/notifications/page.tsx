"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { TableState } from "@/components/ui/TableState";
import { NotificationRow } from "@/components/dashboard/NotificationBell";
import { notificationsApi, useNotificationAction, useNotificationPage, type AppNotification } from "@/lib/api/notifications";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { cn } from "@/lib/utils";

const TABS: [string, string][] = [["", "All"], ["approvals", "Approvals"], ["pos", "POS"], ["inventory", "Inventory"], ["pricing", "Pricing"],
  ["finance", "Finance"], ["purchasing", "Purchasing"], ["system", "System"]];

/** Every notification this person received: by category, unread only, searched, by date; open one to go to its record. */
export default function NotificationsPage() {
  const router = useRouter();
  const [category, setCategory] = useState("");
  const [unread, setUnread] = useState(false);
  const [search, setSearch] = useState("");
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const [page, setPage] = useState(1);
  const term = useDebouncedValue(search.trim());
  const range = periodRange(period);
  const q = useNotificationPage(page, { category: category || undefined, unread, search: term || undefined, from_date: range.from, to_date: range.to });
  const readAll = useNotificationAction(() => notificationsApi.readAll());
  const readOne = useNotificationAction((id: string) => notificationsApi.readOne(id));
  const items = q.data?.data.items ?? [];
  const counts = q.data?.summary?.unread_by_category ?? {};
  const total = q.data?.summary?.unread ?? 0;
  const filtered = !!category || unread || !!term || period.key !== "all";
  const reset = (fn: () => void) => { fn(); setPage(1); };
  const open = (n: AppNotification) => { if (!n.read) readOne.mutate(n.id); if (n.link) router.push(n.link); };

  return (
    <div className="min-w-0 space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3 pesaa-responsive-toolbar">
        <div className="min-w-0">
          <h1 className="pesaa-page-title text-foreground">Notifications</h1>
          <p className="mt-0.5 text-sm text-muted">Approvals, stock, prices and money that need your attention.{total ? ` ${total} unread.` : ""}</p>
        </div>
        <Button variant="outline" disabled={!total} onClick={() => readAll.mutate(undefined)}>Mark all as read</Button>
      </header>
      <div className="rounded-xl border border-border bg-card [&>:first-child]:rounded-t-xl [&>:last-child]:rounded-b-xl">
        <div role="tablist" aria-label="Category" className="no-scrollbar flex gap-1 overflow-x-auto border-b border-border px-3 py-2">
          {TABS.map(([v, l]) => {
            const n = v ? counts[v] ?? 0 : total;
            return <button key={v} type="button" role="tab" aria-selected={category === v} onClick={() => reset(() => setCategory(v))}
              className={cn("inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold", category === v ? "bg-accent/10 text-accent" : "text-muted hover:text-foreground")}>
              {l}{n > 0 && <span className="rounded-full bg-(--warning)/15 px-1.5 text-[10px] text-(--warning)">{n > 99 ? "99+" : n}</span>}</button>;
          })}
        </div>
        <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
          <Input aria-label="Search notifications" placeholder="Search title, detail or reference" className="w-full sm:max-w-xs" value={search} onChange={(e) => reset(() => setSearch(e.target.value))} />
          <PeriodFilter value={period} onChange={(v) => reset(() => setPeriod(v))} label="Date" />
          <Select aria-label="Read status" className="w-full sm:w-40" value={unread ? "unread" : ""} onChange={(e) => reset(() => setUnread(e.target.value === "unread"))}>
            <option value="">Read and unread</option><option value="unread">Unread only</option>
          </Select>
        </div>
        {q.isLoading || q.error || !items.length
          ? <div className="p-4"><TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={!items.length} filtered={filtered}
              onClearFilters={() => reset(() => { setCategory(""); setUnread(false); setSearch(""); setPeriod(ALL_TIME); })}
              title="No notifications yet" hint="Approvals, low stock, transfers, price changes and expenses show up here as they happen." /></div>
          : <>
            <div className="divide-y divide-border">{items.map((n) => <NotificationRow key={n.id} n={n} onOpen={open} />)}</div>
            <Pagination page={page} pageSize={20} total={q.data?.data.total ?? 0} onPageChange={setPage} itemLabel="notifications" />
          </>}
      </div>
    </div>
  );
}
