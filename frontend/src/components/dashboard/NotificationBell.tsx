"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Bell } from "lucide-react";
import { notificationsApi, useNotificationAction, useRecentNotifications, type AppNotification } from "@/lib/api/notifications";
import { cn } from "@/lib/utils";

const TABS: [string, string][] = [["", "All"], ["approvals", "Approvals"], ["pos", "POS"], ["inventory", "Inventory"], ["finance", "Finance"]];
const DOT = { info: "bg-sky-500", warning: "bg-(--warning)", critical: "bg-(--error)" } as const;

export const ago = (iso: string) => {
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
};

/** One notification as a row: severity dot, title, short detail, reference and when; bold until read. */
export function NotificationRow({ n, onOpen }: { n: AppNotification; onOpen: (n: AppNotification) => void }) {
  return (
    <button type="button" onClick={() => onOpen(n)} className={cn("flex w-full gap-3 px-4 py-3 text-left hover:bg-surface focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent", !n.read && "bg-accent/[0.04]")}>
      <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", DOT[n.severity] ?? DOT.info, n.read && "opacity-30")} aria-hidden />
      <span className="min-w-0 flex-1">
        <span className={cn("block truncate text-sm", n.read ? "text-foreground" : "font-semibold text-foreground")}>{n.title}</span>
        {n.body && <span className="block truncate text-xs text-muted">{n.body}</span>}
        <span className="mt-0.5 block text-[11px] text-muted">{[n.reference, ago(n.created_at)].filter(Boolean).join(" · ")}</span>
      </span>
      {!n.read && <span className="sr-only">Unread</span>}
    </button>
  );
}

/** The bell in the top bar: unread count, the latest notifications by category, mark read, and the full list. */
export function NotificationBell() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const q = useRecentNotifications();
  const readAll = useNotificationAction(() => notificationsApi.readAll());
  const readOne = useNotificationAction((id: string) => notificationsApi.readOne(id));
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const unread = q.data?.unread ?? 0;
  const items = (q.data?.items ?? []).filter((n) => !tab || n.category === tab).slice(0, 12);
  const openOne = (n: AppNotification) => {
    if (!n.read) readOne.mutate(n.id);
    setOpen(false);
    if (n.link) router.push(n.link);
  };

  return (
    <div ref={ref} className="relative shrink-0">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-haspopup="dialog"
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"} className="relative flex h-9 w-9 items-center justify-center rounded-lg text-muted hover:bg-surface sm:h-11 sm:w-11">
        <Bell size={18} />
        {unread > 0 && <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-(--error) px-1 text-[10px] font-bold leading-none text-white sm:right-1.5 sm:top-1.5">{unread > 99 ? "99+" : unread}</span>}
      </button>
      {open && (
        <div role="dialog" aria-label="Notifications" className="fixed inset-x-2 top-16 z-50 overflow-hidden rounded-xl border border-border bg-card shadow-lg sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:mt-2 sm:w-96">
          <header className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
            <p className="text-sm font-semibold text-foreground">Notifications{unread ? <span className="ml-1.5 text-xs font-medium text-muted">{unread} unread</span> : null}</p>
            {unread > 0 && <button type="button" onClick={() => readAll.mutate(undefined)} className="text-xs font-semibold text-accent hover:underline">Mark all as read</button>}
          </header>
          <div role="tablist" aria-label="Show" className="no-scrollbar flex gap-1 overflow-x-auto border-b border-border px-3 py-2">
            {TABS.map(([v, l]) => <button key={v} type="button" role="tab" aria-selected={tab === v} onClick={() => setTab(v)}
              className={cn("shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold", tab === v ? "bg-accent/10 text-accent" : "text-muted hover:text-foreground")}>{l}</button>)}
          </div>
          <div className="max-h-[min(60vh,420px)] divide-y divide-border overflow-y-auto">
            {q.isLoading ? <p className="px-4 py-6 text-center text-sm text-muted">Loading…</p>
              : !items.length ? <p className="px-4 py-8 text-center text-sm text-muted">Nothing new here.</p>
              : items.map((n) => <NotificationRow key={n.id} n={n} onOpen={openOne} />)}
          </div>
          <Link href="/notifications" onClick={() => setOpen(false)} className="block border-t border-border px-4 py-2.5 text-center text-sm font-semibold text-accent hover:bg-surface">View all notifications</Link>
        </div>
      )}
    </div>
  );
}
