"use client";
import type { ReactNode } from "react";
import { Badge } from "@/components/insurance/shared";
import { ITEM_STATUS, type ItemStatus } from "@/lib/api/hospitality";
import { formatBase } from "@/lib/money";

export { Badge };
export const money = (value: number | null | undefined) => formatBase(value ?? 0);

export function HospitalityHeader({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-start justify-between gap-3 pesaa-responsive-toolbar">
      <div className="min-w-0">
        <h1 className="pesaa-page-title text-foreground">{title}</h1>
        <p className="mt-0.5 text-sm text-muted">{description}</p>
      </div>
      {children && <div className="flex flex-wrap gap-2">{children}</div>}
    </header>
  );
}

export function ItemBadge({ status }: { status: ItemStatus }) {
  const s = ITEM_STATUS[status];
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

/** "12 min" / "1 h 05" since a time. */
export function elapsed(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}`;
}
